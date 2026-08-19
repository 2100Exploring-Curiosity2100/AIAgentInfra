"""Kanban 多代理协作系统

灵感来源：HermesAgent v0.20.3（The Herald Release，2026.8.16）
核心特性：心跳检测、僵尸进程回收、幻觉恢复、每任务重试预算、自动阻塞未完成退出

上游演进参考（v0.13.0 Tenacity Release → v0.20.3）：
- v0.17.0：后台异步子代理（delegate_task background），子代理 watch-windows 监控
- v0.18.0：后台 fan-out 多子代理并行、代理自验证（完成契约 + pre_verify 钩子）
- v0.19.0：子代理实时转录、持久后台委派、交付义务账本（崩溃不丢回复）
- v0.20.0：A2A v1.0 代理间协议、工具自恢复（迭代上限 90→500）
"""
import asyncio
import time
from collections.abc import Callable
from enum import Enum
from typing import Any
from uuid import uuid4

import structlog
from pydantic import BaseModel, Field

from agent_infra_agent.models import AgentResult, AgentStatus
from agent_infra_orchestration.observability.metrics import (
    increment_kanban_claim_counter,
    increment_kanban_complete_counter,
    increment_kanban_fail_counter,
    increment_kanban_zombie_reclaim_counter,
)

logger = structlog.get_logger(__name__)


class KanbanTaskStatus(str, Enum):
    """Kanban 任务状态"""
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    IN_REVIEW = "in_review"
    DONE = "done"
    BLOCKED = "blocked"
    FAILED = "failed"


class KanbanTask(BaseModel):
    """Kanban 任务模型"""
    task_id: str = Field(default_factory=lambda: str(uuid4()))
    title: str = Field(..., description="任务标题")
    description: str = Field(default="", description="任务描述")
    status: KanbanTaskStatus = Field(default=KanbanTaskStatus.TODO, description="任务状态")
    assignee_id: str | None = Field(default=None, description="分配的 Agent ID")
    priority: int = Field(default=0, description="优先级")
    retry_count: int = Field(default=0, description="已重试次数")
    max_retries: int = Field(default=3, description="最大重试次数")
    heartbeat_at: float | None = Field(default=None, description="最近心跳时间")
    claimed_at: float | None = Field(default=None, description="认领时间")
    completed_at: float | None = Field(default=None, description="完成时间")
    dependencies: list[str] = Field(default_factory=list, description="依赖任务 ID 列表")
    result: AgentResult | None = Field(default=None, description="执行结果")
    metadata: dict[str, Any] = Field(default_factory=dict)


class HeartbeatConfig(BaseModel):
    """心跳配置"""
    interval_seconds: float = Field(default=30.0, description="心跳间隔（秒）")
    timeout_seconds: float = Field(default=90.0, description="心跳超时（秒），超过视为僵尸")
    zombie_check_interval: float = Field(
        default=20.0,
        description="僵尸检测间隔（秒），应明显小于心跳超时以避免回收延迟（O9 优化）",
    )
    immediate_check_on_claim: bool = Field(
        default=True,
        description="代理认领任务后立即触发一次僵尸检测，缩短其他僵尸任务的发现延迟（O9）",
    )


class KanbanBoard(BaseModel):
    """Kanban 看板模型"""
    board_id: str = Field(default_factory=lambda: str(uuid4()))
    name: str = Field(default="Default Board", description="看板名称")
    tasks: dict[str, KanbanTask] = Field(default_factory=dict, description="任务字典")
    created_at: float = Field(default_factory=time.time, description="创建时间")
    metadata: dict[str, Any] = Field(default_factory=dict)


class KanbanManager:
    """Kanban 多代理协作管理器

    核心能力：
    - 心跳检测：代理定期发送心跳，超时标记为僵尸
    - 僵尸回收：自动回收僵尸任务，放回待办队列
    - 幻觉恢复：检测代理声称完成但实际未完成的情况
    - 每任务重试预算：每个任务有独立的重试次数限制
    - 自动阻塞：代理未正常退出时自动阻塞任务
    """

    def __init__(
        self,
        heartbeat_config: HeartbeatConfig | None = None,
        hallucination_checker: Callable[[KanbanTask, AgentResult], bool] | None = None,
    ):
        self._boards: dict[str, KanbanBoard] = {}
        self._heartbeat_config = heartbeat_config or HeartbeatConfig()
        self._hallucination_checker = hallucination_checker or self._default_hallucination_check
        self._heartbeat_task: asyncio.Task | None = None
        self._running = False
        self._last_hallucination_reason: str | None = None
        # 保护看板状态读写（认领/回收/完成/失败）的并发临界区
        self._lock = asyncio.Lock()
        self._logger = logger.bind(component="KanbanManager")

    async def start(self) -> None:
        """启动 Kanban 管理器，开始心跳检测"""
        self._running = True
        self._heartbeat_task = asyncio.create_task(self._zombie_detection_loop())
        # O9 优化：启动后立即执行一次僵尸检测，避免首轮空等一个完整检测间隔
        await self._reclaim_zombie_tasks()
        self._logger.info("Kanban 管理器已启动")

    def update_config(self, heartbeat_config: HeartbeatConfig) -> None:
        """O7 热更新：替换心跳配置，使新的超时/检测间隔立即对运行中的检测循环生效

        检测循环每次迭代读取 self._heartbeat_config，引用替换是原子的，
        不会与正在执行的回收临界区产生竞态。
        """
        self._heartbeat_config = heartbeat_config
        self._logger.info(
            "Kanban 心跳配置已热更新",
            timeout_seconds=heartbeat_config.timeout_seconds,
            interval_seconds=heartbeat_config.interval_seconds,
            zombie_check_interval=heartbeat_config.zombie_check_interval,
        )

    async def stop(self) -> None:
        """停止 Kanban 管理器"""
        self._running = False
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
        self._logger.info("Kanban 管理器已停止")

    def create_board(self, name: str = "Default Board", board_id: str | None = None) -> KanbanBoard:
        """创建新的 Kanban 看板"""
        board = KanbanBoard(
            board_id=board_id or str(uuid4()),
            name=name,
        )
        self._boards[board.board_id] = board
        self._logger.info("创建看板", board_id=board.board_id, name=name)
        return board

    def get_board(self, board_id: str) -> KanbanBoard | None:
        """获取看板"""
        return self._boards.get(board_id)

    def add_task(
        self,
        board_id: str,
        title: str,
        description: str = "",
        priority: int = 0,
        dependencies: list[str] | None = None,
        max_retries: int = 3,
    ) -> KanbanTask | None:
        """向看板添加任务"""
        board = self._boards.get(board_id)
        if board is None:
            self._logger.error("看板不存在", board_id=board_id)
            return None

        task = KanbanTask(
            title=title,
            description=description,
            priority=priority,
            dependencies=dependencies or [],
            max_retries=max_retries,
        )
        board.tasks[task.task_id] = task
        self._logger.info("添加任务", board_id=board_id, task_id=task.task_id, title=title)
        return task

    async def claim_task(self, board_id: str, agent_id: str) -> KanbanTask | None:
        """代理认领任务

        按优先级选择可执行的 TODO 任务（依赖已满足）。
        加锁防止多代理并发认领同一任务。
        """
        async with self._lock:
            board = self._boards.get(board_id)
            if board is None:
                return None

            available = self._get_available_tasks(board)
            if not available:
                return None

            available.sort(key=lambda t: t.priority, reverse=True)
            task = available[0]

            task.status = KanbanTaskStatus.IN_PROGRESS
            task.assignee_id = agent_id
            task.claimed_at = time.time()
            task.heartbeat_at = time.time()

        self._logger.info(
            "任务已认领",
            task_id=task.task_id,
            agent_id=agent_id,
            title=task.title,
        )

        # O9 优化：认领成功后触发一次即时僵尸检测，缩短其他僵尸任务的发现延迟。
        # 在锁外以 fire-and-forget 方式执行，避免与临界区锁产生死锁。
        if self._heartbeat_config.immediate_check_on_claim and self._running:
            asyncio.create_task(self._reclaim_zombie_tasks())

        # O5 可观测性：任务认领计数
        increment_kanban_claim_counter()
        return task

    def heartbeat(self, board_id: str, task_id: str, agent_id: str) -> bool:
        """代理发送心跳"""
        board = self._boards.get(board_id)
        if board is None:
            return False

        task = board.tasks.get(task_id)
        if task is None or task.assignee_id != agent_id:
            return False

        task.heartbeat_at = time.time()
        return True

    async def complete_task(
        self,
        board_id: str,
        task_id: str,
        agent_id: str,
        result: AgentResult,
    ) -> bool:
        """代理完成任务

        包含幻觉检测：如果代理声称完成但结果可疑，自动阻塞任务并记录幻觉原因
        """
        async with self._lock:
            board = self._boards.get(board_id)
            if board is None:
                return False

            task = board.tasks.get(task_id)
            if task is None or task.assignee_id != agent_id:
                return False

            if self._hallucination_checker(task, result):
                task.status = KanbanTaskStatus.BLOCKED
                task.result = result
                task.completed_at = time.time()
                reason = self._last_hallucination_reason
                task.metadata["hallucination_reason"] = reason
                self._logger.warning(
                    "幻觉检测触发，任务已阻塞",
                    task_id=task_id,
                    agent_id=agent_id,
                    reason=reason,
                )
                return False

            task.status = KanbanTaskStatus.DONE
            task.result = result
            task.completed_at = time.time()
        self._logger.info("任务已完成", task_id=task_id, agent_id=agent_id)
        # O5 可观测性：任务完成计数
        increment_kanban_complete_counter()
        return True

    async def fail_task(
        self,
        board_id: str,
        task_id: str,
        agent_id: str,
        error: str,
    ) -> bool:
        """标记任务失败，如果未超过重试预算则放回 TODO"""
        async with self._lock:
            board = self._boards.get(board_id)
            if board is None:
                return False

            task = board.tasks.get(task_id)
            if task is None or task.assignee_id != agent_id:
                return False

            task.retry_count += 1
            if task.retry_count < task.max_retries:
                task.status = KanbanTaskStatus.TODO
                task.assignee_id = None
                task.claimed_at = None
                task.heartbeat_at = None
                self._logger.info(
                    "任务失败，放回待办",
                    task_id=task_id,
                    retry_count=task.retry_count,
                    max_retries=task.max_retries,
                )
            else:
                task.status = KanbanTaskStatus.FAILED
                task.completed_at = time.time()
                self._logger.error(
                    "任务超过最大重试次数",
                    task_id=task_id,
                    retry_count=task.retry_count,
                )
            # O5 可观测性：任务失败计数（含放回重试与彻底失败）
            increment_kanban_fail_counter()
            return True

    def get_board_status(self, board_id: str) -> dict[str, Any] | None:
        """获取看板状态概览"""
        board = self._boards.get(board_id)
        if board is None:
            return None

        status_counts = {s.value: 0 for s in KanbanTaskStatus}
        for task in board.tasks.values():
            status_counts[task.status.value] += 1

        return {
            "board_id": board_id,
            "name": board.name,
            "total_tasks": len(board.tasks),
            "status_counts": status_counts,
            "tasks": {
                tid: {
                    "title": t.title,
                    "status": t.status.value,
                    "assignee": t.assignee_id,
                    "retry_count": t.retry_count,
                }
                for tid, t in board.tasks.items()
            },
        }

    def _get_available_tasks(self, board: KanbanBoard) -> list[KanbanTask]:
        """获取可执行的任务（TODO 且依赖已满足）"""
        available = []
        for task in board.tasks.values():
            if task.status != KanbanTaskStatus.TODO:
                continue
            deps_met = all(
                board.tasks.get(dep_id) and board.tasks[dep_id].status == KanbanTaskStatus.DONE
                for dep_id in task.dependencies
                if dep_id in board.tasks
            )
            if deps_met:
                available.append(task)
        return available

    async def _zombie_detection_loop(self) -> None:
        """僵尸任务检测循环"""
        while self._running:
            try:
                await asyncio.sleep(self._heartbeat_config.zombie_check_interval)
                await self._reclaim_zombie_tasks()
            except asyncio.CancelledError:
                break
            except Exception as e:
                self._logger.error("僵尸检测异常", error=str(e))

    async def _reclaim_zombie_tasks(self) -> None:
        """回收僵尸任务（与认领/完成/失败共享锁，避免并发竞态）"""
        now = time.time()
        timeout = self._heartbeat_config.timeout_seconds
        reclaimed = 0

        async with self._lock:
            for board in self._boards.values():
                for task in board.tasks.values():
                    if task.status != KanbanTaskStatus.IN_PROGRESS:
                        continue
                    if task.heartbeat_at is None:
                        continue
                    if (now - task.heartbeat_at) > timeout:
                        reclaimed += 1
                        task.retry_count += 1
                        if task.retry_count < task.max_retries:
                            task.status = KanbanTaskStatus.TODO
                            task.assignee_id = None
                            task.claimed_at = None
                            task.heartbeat_at = None
                            self._logger.warning(
                                "回收僵尸任务",
                                task_id=task.task_id,
                                retry_count=task.retry_count,
                            )
                        else:
                            task.status = KanbanTaskStatus.FAILED
                            task.completed_at = now
                            self._logger.error(
                                "僵尸任务超过最大重试次数",
                                task_id=task.task_id,
                            )

        # O5 可观测性：僵尸任务回收计数（锁外上报，避免阻塞临界区）
        if reclaimed:
            for _ in range(reclaimed):
                increment_kanban_zombie_reclaim_counter()

    @staticmethod
    def _keyword_overlap(a: str, b: str) -> float:
        """计算两段文本的关键词重叠率（基于词集合 Jaccard 近似）"""
        import re

        def tokens(s: str) -> set[str]:
            return {t for t in re.split(r"\W+", s.lower()) if len(t) >= 2}

        ta, tb = tokens(a), tokens(b)
        if not ta or not tb:
            return 0.0
        return len(ta & tb) / len(ta | tb)

    def _default_hallucination_check(self, task: KanbanTask, result: AgentResult) -> bool:
        """默认幻觉检测（实质化，HermesAgent v0.20 幻觉恢复特性）

        检测"代理声称完成但实际未完成"的多维信号，命中任一即判定为可疑：
        1. 状态失败却标记完成
        2. 输出与错误同时缺失（无交付物）
        3. 声明成功但携带 error 信息
        4. 输出过短（< 20 字符）且与任务描述几乎无语义关联
        5. 多次重试（retry_count>0）后进度仍为 0 却声称完成
        6. 输出含典型失败/未实现特征词（TODO / not implemented / 失败 / 出错）
        """
        self._last_hallucination_reason = None

        # 1. 状态失败
        if result.status == AgentStatus.FAILED:
            self._last_hallucination_reason = "result_status_failed"
            return True

        # 2. 无任何交付物
        output = result.output
        if (output is None or str(output).strip() == "") and result.error is None:
            self._last_hallucination_reason = "empty_output_no_deliverable"
            return True

        # 3. 声明成功但带 error
        if result.error is not None and str(result.error).strip():
            self._last_hallucination_reason = "success_claim_with_error"
            return True

        output_text = str(output or "")

        # 4. 极短输出且与任务无语义关联
        if len(output_text.strip()) < 20:
            overlap = self._keyword_overlap(output_text, task.title + " " + task.description)
            if overlap < 0.1:
                self._last_hallucination_reason = "short_output_low_relevance"
                return True

        # 5. 重试后仍无进展却声称完成
        if task.retry_count > 0 and (task.progress or 0.0) <= 0.0:
            self._last_hallucination_reason = "retried_without_progress"
            return True

        # 6. 典型失败/未实现特征词
        failure_markers = [
            "not implemented", "todo", "unimplemented", "未实现",
            "失败", "出错", "error occurred", "无法完成",
        ]
        lowered = output_text.lower()
        for marker in failure_markers:
            if marker in lowered:
                self._last_hallucination_reason = f"failure_marker:{marker}"
                return True

        return False
