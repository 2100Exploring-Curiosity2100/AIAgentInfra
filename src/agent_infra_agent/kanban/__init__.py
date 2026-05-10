"""Kanban 多代理协作系统

灵感来源：HermesAgent v0.13.0 Tenacity Release
核心特性：心跳检测、僵尸进程回收、幻觉恢复、每任务重试预算、自动阻塞未完成退出
"""
import asyncio
import time
from enum import Enum
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

import structlog

from pydantic import BaseModel, Field

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.models import AgentResult, AgentStatus, TaskDefinition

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
    assignee_id: Optional[str] = Field(default=None, description="分配的 Agent ID")
    priority: int = Field(default=0, description="优先级")
    retry_count: int = Field(default=0, description="已重试次数")
    max_retries: int = Field(default=3, description="最大重试次数")
    heartbeat_at: Optional[float] = Field(default=None, description="最近心跳时间")
    claimed_at: Optional[float] = Field(default=None, description="认领时间")
    completed_at: Optional[float] = Field(default=None, description="完成时间")
    dependencies: List[str] = Field(default_factory=list, description="依赖任务 ID 列表")
    result: Optional[AgentResult] = Field(default=None, description="执行结果")
    metadata: Dict[str, Any] = Field(default_factory=dict)


class HeartbeatConfig(BaseModel):
    """心跳配置"""
    interval_seconds: float = Field(default=30.0, description="心跳间隔（秒）")
    timeout_seconds: float = Field(default=90.0, description="心跳超时（秒），超过视为僵尸")
    zombie_check_interval: float = Field(default=60.0, description="僵尸检测间隔（秒）")


class KanbanBoard(BaseModel):
    """Kanban 看板模型"""
    board_id: str = Field(default_factory=lambda: str(uuid4()))
    name: str = Field(default="Default Board", description="看板名称")
    tasks: Dict[str, KanbanTask] = Field(default_factory=dict, description="任务字典")
    created_at: float = Field(default_factory=time.time, description="创建时间")
    metadata: Dict[str, Any] = Field(default_factory=dict)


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
        heartbeat_config: Optional[HeartbeatConfig] = None,
        hallucination_checker: Optional[Callable[[KanbanTask, AgentResult], bool]] = None,
    ):
        self._boards: Dict[str, KanbanBoard] = {}
        self._heartbeat_config = heartbeat_config or HeartbeatConfig()
        self._hallucination_checker = hallucination_checker or self._default_hallucination_check
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._running = False
        self._logger = logger.bind(component="KanbanManager")

    async def start(self) -> None:
        """启动 Kanban 管理器，开始心跳检测"""
        self._running = True
        self._heartbeat_task = asyncio.create_task(self._zombie_detection_loop())
        self._logger.info("Kanban 管理器已启动")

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

    def create_board(self, name: str = "Default Board", board_id: Optional[str] = None) -> KanbanBoard:
        """创建新的 Kanban 看板"""
        board = KanbanBoard(
            board_id=board_id or str(uuid4()),
            name=name,
        )
        self._boards[board.board_id] = board
        self._logger.info("创建看板", board_id=board.board_id, name=name)
        return board

    def get_board(self, board_id: str) -> Optional[KanbanBoard]:
        """获取看板"""
        return self._boards.get(board_id)

    def add_task(
        self,
        board_id: str,
        title: str,
        description: str = "",
        priority: int = 0,
        dependencies: Optional[List[str]] = None,
        max_retries: int = 3,
    ) -> Optional[KanbanTask]:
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

    async def claim_task(self, board_id: str, agent_id: str) -> Optional[KanbanTask]:
        """代理认领任务

        按优先级选择可执行的 TODO 任务（依赖已满足）
        """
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

        包含幻觉检测：如果代理声称完成但结果可疑，自动阻塞任务
        """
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
            self._logger.warning(
                "幻觉检测触发，任务已阻塞",
                task_id=task_id,
                agent_id=agent_id,
            )
            return False

        task.status = KanbanTaskStatus.DONE
        task.result = result
        task.completed_at = time.time()
        self._logger.info("任务已完成", task_id=task_id, agent_id=agent_id)
        return True

    async def fail_task(
        self,
        board_id: str,
        task_id: str,
        agent_id: str,
        error: str,
    ) -> bool:
        """标记任务失败，如果未超过重试预算则放回 TODO"""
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
        return True

    def get_board_status(self, board_id: str) -> Optional[Dict[str, Any]]:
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

    def _get_available_tasks(self, board: KanbanBoard) -> List[KanbanTask]:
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
        """回收僵尸任务"""
        now = time.time()
        timeout = self._heartbeat_config.timeout_seconds

        for board in self._boards.values():
            for task in board.tasks.values():
                if task.status != KanbanTaskStatus.IN_PROGRESS:
                    continue
                if task.heartbeat_at is None:
                    continue
                if (now - task.heartbeat_at) > timeout:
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

    @staticmethod
    def _default_hallucination_check(task: KanbanTask, result: AgentResult) -> bool:
        """默认幻觉检测：检查结果是否为空或明显异常"""
        if result.status == AgentStatus.FAILED:
            return True
        if result.output is None and result.error is None:
            return True
        return False
