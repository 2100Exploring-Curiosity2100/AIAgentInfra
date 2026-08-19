from datetime import datetime, timezone
from collections import OrderedDict
from typing import TYPE_CHECKING, Any
import asyncio
import uuid

import structlog

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.config import AgentSettings
from agent_infra_agent.evolution.engine import EvolutionEngine
from agent_infra_agent.models import (
    AgentResult,
    AgentType,
    HermesAgentConfig,
    TaskDefinition,
    TodoItem,
    TodoStatus,
)

if TYPE_CHECKING:
    from agent_infra_agent.sub_agents.dispatcher import SubAgentDispatcher

logger = structlog.get_logger(__name__)


class HermesAgent(BaseAgent):
    """HermesAgent - 融合 Hermes 自我进化能力的专业子代理

    核心能力：
    - 闭环学习：任务完成后自动记录经验、触发学习循环
    - 技能提醒（Skill Nudge）：任务开始前查询相关技能
    - 技能自动创建：多次成功执行后自动提炼技能模板
    - 会话搜索：搜索历史会话获取跨会话上下文
    - write_todos：DeepAgents 风格的任务分解
    - 子代理委派：将子任务委派给其他专业代理
    - Kanban 协作：多代理看板协作（对齐 HermesAgent v0.20.3）
    - 目标锁定：/goal 机制保持聚焦（对齐 HermesAgent v0.20.3）
    - 主动记忆：对话前自动召回相关记忆
    """

    def __init__(
        self, config: HermesAgentConfig | None = None, settings: AgentSettings | None = None
    ):
        hermes_config = config or HermesAgentConfig(
            agent_id="hermes_default",
            agent_type=AgentType.HERMES,
            name="HermesAgent",
            description="融合自我进化能力的专业子代理",
        )
        super().__init__(config=hermes_config, settings=settings)
        self._hermes_config = hermes_config
        self._evolution_engine: EvolutionEngine | None = None
        self._dispatcher: SubAgentDispatcher | None = None
        self._todos: list[TodoItem] = []
        self._session_records: list[dict[str, Any]] = []
        self._kanban_manager: Any | None = None
        self._goal_manager: Any | None = None
        self._active_memory: Any | None = None
        # 后台异步子代理任务表（HermesAgent v0.17.0 delegate_task background）
        self._background_tasks: dict[str, asyncio.Future] = {}
        # 使用 OrderedDict 实现 LRU：超过上限后淘汰最久未访问的后台结果，避免内存无限增长
        self._background_results: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        # 会话/消息存储上限，避免无限增长（O3）
        self._max_background_results: int = 1000
        self._max_session_records: int = 1000

    @property
    def agent_type(self) -> AgentType:
        return AgentType.HERMES

    async def initialize(self) -> None:
        """初始化 HermesAgent，创建进化引擎和调度器"""
        await super().initialize()
        if self._hermes_config.evolution_enabled:
            self._evolution_engine = EvolutionEngine(settings=self._settings)
        from agent_infra_agent.sub_agents.dispatcher import SubAgentDispatcher
        self._dispatcher = SubAgentDispatcher(settings=self._settings)

        if self._hermes_config.kanban_enabled:
            from agent_infra_agent.kanban import HeartbeatConfig, KanbanManager
            heartbeat_config = HeartbeatConfig(
                interval_seconds=self._settings.KANBAN_HEARTBEAT_INTERVAL,
                timeout_seconds=self._settings.KANBAN_ZOMBIE_TIMEOUT,
            )
            self._kanban_manager = KanbanManager(heartbeat_config=heartbeat_config)
            await self._kanban_manager.start()

        if self._hermes_config.goal_enabled:
            from agent_infra_agent.goal import GoalManager
            self._goal_manager = GoalManager(max_active_goals=self._settings.GOAL_MAX_ACTIVE)

        if self._hermes_config.active_memory_enabled:
            from agent_infra_capability.memory.active_memory import (
                ActiveMemoryConfig,
                ActiveMemoryEngine,
                RecallMode,
            )
            active_memory_config = ActiveMemoryConfig(
                recall_mode=RecallMode(self._settings.ACTIVE_MEMORY_RECALL_MODE),
                max_recall_items=self._settings.ACTIVE_MEMORY_MAX_RECALL,
            )
            self._active_memory = ActiveMemoryEngine(config=active_memory_config)

        self._logger.info(
            "HermesAgent 初始化完成",
            evolution_enabled=self._hermes_config.evolution_enabled,
            kanban_enabled=self._hermes_config.kanban_enabled,
            goal_enabled=self._hermes_config.goal_enabled,
            active_memory_enabled=self._hermes_config.active_memory_enabled,
        )

    async def reload_settings(self) -> None:
        """O7 热更新：重新从 .env 加载配置并应用到运行中的组件

        无需重启进程即可使 Kanban 心跳参数、Goal 活跃上限、ActiveMemory 召回
        参数等运行配置生效。仅在 initialize 之后、shutdown 之前有效。
        """
        # 重新加载磁盘上的最新配置
        self._settings = AgentSettings.reload()
        self._hermes_config = HermesAgentConfig.from_settings(self._settings)
        self._logger.info("配置已从 .env 热重载", service=self._settings.SERVICE_NAME)

        # 应用 Kanban 心跳配置
        if self._kanban_manager is not None:
            from agent_infra_agent.kanban import HeartbeatConfig
            heartbeat_config = HeartbeatConfig(
                interval_seconds=self._settings.KANBAN_HEARTBEAT_INTERVAL,
                timeout_seconds=self._settings.KANBAN_ZOMBIE_TIMEOUT,
            )
            self._kanban_manager.update_config(heartbeat_config)

        # 应用 Goal 活跃上限
        if self._goal_manager is not None:
            self._goal_manager.update_config(
                max_active_goals=self._settings.GOAL_MAX_ACTIVE
            )

        # 应用 ActiveMemory 召回配置
        if self._active_memory is not None:
            from agent_infra_capability.memory.active_memory import (
                ActiveMemoryConfig,
                RecallMode,
            )
            active_memory_config = ActiveMemoryConfig(
                recall_mode=RecallMode(self._settings.ACTIVE_MEMORY_RECALL_MODE),
                max_recall_items=self._settings.ACTIVE_MEMORY_MAX_RECALL,
            )
            self._active_memory.update_config(active_memory_config)

    async def shutdown(self) -> None:
        """关闭 HermesAgent

        先取消仍在运行的后台子代理任务，避免 shutdown 后这些任务
        访问已被置空的 _dispatcher / _active_memory 产生悬挂引用与日志噪声。
        """
        # 取消所有未完成的后台任务
        pending = [t for t in self._background_tasks.values() if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            # 等待取消完成（忽略 CancelledError，避免向上抛到主流程）
            await asyncio.gather(*pending, return_exceptions=True)
        self._background_tasks.clear()
        self._background_results.clear()

        if self._kanban_manager:
            await self._kanban_manager.stop()
        self._evolution_engine = None
        self._dispatcher = None
        self._kanban_manager = None
        self._goal_manager = None
        self._active_memory = None
        await super().shutdown()

    async def _process(self, task: TaskDefinition) -> Any:
        """HermesAgent 核心处理逻辑"""
        description = task.description
        input_data = task.input_data or {}

        active_memory_context = {}
        if self._active_memory and self._hermes_config.active_memory_enabled:
            active_memory_context = await self._active_memory.recall(
                session_id=task.metadata.get("session_id", task.task_id),
                current_message=description,
                user_id=task.metadata.get("user_id"),
            )

        goal_context = {}
        if self._goal_manager and self._hermes_config.goal_enabled:
            goal_context = self._goal_manager.get_goal_context()

        relevant_skills = []
        if self._hermes_config.skill_nudge_enabled and self._evolution_engine:
            relevant_skills = await self._evolution_engine.get_relevant_skills(description)
            if relevant_skills:
                self._logger.info("发现相关技能", count=len(relevant_skills))

        session_context = []
        if self._hermes_config.session_search_enabled and self._evolution_engine:
            session_context = await self._evolution_engine.search_sessions(
                description, agent_id=self.agent_id, limit=3
            )

        todos = self.write_todos(description)

        result = {
            "task_id": task.task_id,
            "description": description,
            "relevant_skills": [
                s.get("skill_id", s.get("name", "unknown")) for s in relevant_skills
            ],
            "session_context_count": len(session_context),
            "active_memory_items": len(active_memory_context.get("memories", [])),
            "has_active_goal": goal_context.get("has_active_goal", False),
            "todos": [{"id": t.id, "content": t.content, "status": t.status.value} for t in todos],
            "output": f"HermesAgent 完成任务: {description}",
            "evolution_enabled": self._hermes_config.evolution_enabled,
        }

        if self._evolution_engine:
            await self._evolution_engine.on_task_complete(
                agent_id=self.agent_id,
                task={
                    "task_id": task.task_id,
                    "description": description,
                    "type": task.task_type.value,
                },
                result={"status": "completed", "output": result["output"]},
                feedback=input_data.get("feedback"),
            )

        if self._active_memory and self._hermes_config.active_memory_enabled:
            await self._active_memory.store_conversation_turn(
                session_id=task.metadata.get("session_id", task.task_id),
                user_message=description,
                assistant_message=result["output"],
                user_id=task.metadata.get("user_id"),
            )

        self._record_session(task, result)
        return result

    def delegate_task_background(
        self, description: str, task_type: AgentType | None = None, input_data: dict | None = None
    ) -> str:
        """后台异步子代理委托（HermesAgent v0.17.0 delegate_task background 特性）

        不阻塞当前协程：将任务提交到后台 asyncio 任务，立即返回 background_task_id。
        调用方随后通过 ``get_background_result(bg_id)`` 异步获取结果，支持 watch 模式。

        注意：后台任务会在当前事件循环中运行；若需跨进程/跨重启持久化，
        请结合 external_task_store / 调度器使用。
        """
        bg_id = f"bg_{uuid.uuid4().hex[:12]}"
        effective_type = task_type or AgentType.GENERAL

        async def _run():
            try:
                return await self.delegate_task(effective_type, description, input_data)
            except Exception as exc:  # noqa: BLE001 - 后台任务异常需隔离，不波及主流程
                self._logger.error(
                    "后台子代理任务异常", bg_id=bg_id, error=str(exc)
                )
                return {"bg_id": bg_id, "status": "failed", "error": str(exc)}

        task = asyncio.ensure_future(_run())
        self._background_tasks[bg_id] = task
        self._logger.info("后台子代理任务已提交", bg_id=bg_id, description=description)
        return bg_id

    def _store_background_result(self, bg_id: str, result: dict[str, Any]) -> None:
        """写入后台结果并维护 LRU 顺序，超过上限则淘汰最久结果（O2）"""
        # 若已存在，先移除旧条目以保证 LRU 顺序正确
        self._background_results.pop(bg_id, None)
        self._background_results[bg_id] = result
        while len(self._background_results) > self._max_background_results:
            old_id, _ = self._background_results.popitem(last=False)
            self._logger.debug("后台结果缓存达到上限，淘汰最久结果", bg_id=old_id)

    def _get_background_result(self, bg_id: str) -> dict[str, Any] | None:
        """读取后台结果，命中即移动到末尾标记为最近访问（LRU）"""
        if bg_id not in self._background_results:
            return None
        result = self._background_results.pop(bg_id)
        self._background_results[bg_id] = result
        return result

    async def get_background_result(
        self, background_task_id: str, wait: bool = True, timeout: float | None = None
    ) -> dict[str, Any] | None:
        """获取后台子代理任务结果

        wait=True 时等待任务完成（可选 timeout 秒）；False 时仅返回已完成结果或 None。
        任务完成后结果从活跃表移至完成表（OrderedDict LRU），避免内存无限增长。
        """
        task = self._background_tasks.get(background_task_id)
        if task is None:
            return self._get_background_result(background_task_id)

        if not wait:
            if task.done():
                result = task.result()
                self._store_background_result(background_task_id, result)
                self._background_tasks.pop(background_task_id, None)
                return result
            return None

        try:
            if timeout is not None:
                result = await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            else:
                result = await task
        except asyncio.TimeoutError:
            self._logger.warning(
                "等待后台子代理结果超时", bg_id=background_task_id, timeout=timeout
            )
            return None

        self._store_background_result(background_task_id, result)
        self._background_tasks.pop(background_task_id, None)
        return result

    def list_background_tasks(self) -> list[dict[str, Any]]:
        """列出当前活跃/已完成后台子代理任务概要"""
        active = [
            {"bg_id": bid, "status": "running" if not t.done() else "done"}
            for bid, t in self._background_tasks.items()
        ]
        done = [
            {"bg_id": bid, "status": "completed"}
            for bid in self._background_results.keys()
        ]
        return active + done

    def write_todos(self, task_description: str) -> list[TodoItem]:
        """DeepAgents 风格的任务分解工具"""
        todos = []
        lower = task_description.lower()

        if "研究" in lower or "research" in lower:
            steps = ["收集相关资料", "分析核心问题", "综合研究发现", "撰写研究报告"]
        elif "开发" in lower or "实现" in lower or "develop" in lower or "implement" in lower:
            steps = ["需求分析", "设计方案", "编码实现", "测试验证", "文档编写"]
        elif "运维" in lower or "部署" in lower or "ops" in lower or "deploy" in lower:
            steps = ["环境检查", "配置准备", "执行部署", "验证结果", "监控设置"]
        elif "数据" in lower or "分析" in lower or "data" in lower or "analyze" in lower:
            steps = ["数据收集", "数据清洗", "数据分析", "结果可视化", "报告生成"]
        else:
            steps = ["理解任务需求", "制定执行计划", "执行核心步骤", "验证执行结果"]

        for i, step in enumerate(steps):
            todos.append(TodoItem(
                content=f"{step}：{task_description}",
                status=TodoStatus.PENDING,
                priority=i + 1,
            ))

        self._todos = todos
        self._logger.info("任务分解完成", task=task_description, todo_count=len(todos))
        return todos

    async def delegate_task(
        self, task_type: AgentType, description: str, input_data: dict | None = None,
        dispatch_depth: int = 0,
    ) -> AgentResult | None:
        """子代理委派工具

        dispatch_depth: 当前委派深度，透传给调度器以执行递归深度上限保护。
        """
        if not self._dispatcher:
            self._logger.warning("调度器未初始化，无法委派任务")
            return None

        from agent_infra_agent.models import TaskDefinition
        sub_task = TaskDefinition(
            task_id=f"delegated_{hash(description) % 10000}",
            task_type=task_type,
            description=description,
            input_data=input_data or {},
        )

        self._logger.info("委派子任务", task_type=task_type.value, description=description)
        result = await self._dispatcher.dispatch(sub_task, depth=dispatch_depth + 1)
        return result

    async def search_sessions(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """搜索历史会话记录"""
        if self._evolution_engine:
            return await self._evolution_engine.search_sessions(
                query, agent_id=self.agent_id, limit=limit
            )
        return []

    def get_todos(self) -> list[TodoItem]:
        """获取当前待办事项列表"""
        return self._todos

    def update_todo_status(self, todo_id: str, status: TodoStatus) -> bool:
        """更新待办事项状态"""
        for todo in self._todos:
            if todo.id == todo_id:
                todo.status = status
                return True
        return False

    def _record_session(self, task: TaskDefinition, result: Any) -> None:
        """记录会话到历史（超出上限时丢弃最旧记录，避免无限增长，O3）"""
        self._session_records.append({
            "task_id": task.task_id,
            "description": task.description,
            "result_summary": str(result)[:200] if result else "",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        if len(self._session_records) > self._max_session_records:
            # 丢弃最旧的记录，保留最新的 _max_session_records 条
            del self._session_records[: len(self._session_records) - self._max_session_records]

    async def set_goal(self, description: str, max_turns: int = 50) -> Any | None:
        """设置目标（/goal 命令）"""
        if not self._goal_manager:
            self._logger.warning("目标管理器未启用")
            return None
        return self._goal_manager.set_goal(description, max_turns=max_turns)

    async def advance_goal(self) -> dict[str, Any]:
        """推进目标轮次"""
        if not self._goal_manager:
            return {"status": "no_goal", "message": "目标管理器未启用"}
        return self._goal_manager.advance_turn()

    async def complete_goal(self, goal_id: str | None = None) -> bool:
        """完成目标"""
        if not self._goal_manager:
            return False
        return self._goal_manager.complete_goal(goal_id)

    async def claim_kanban_task(self, board_id: str) -> Any | None:
        """从 Kanban 看板认领任务"""
        if not self._kanban_manager:
            self._logger.warning("Kanban 管理器未启用")
            return None
        return await self._kanban_manager.claim_task(board_id, self.agent_id)

    def kanban_heartbeat(self, board_id: str, task_id: str) -> bool:
        """发送 Kanban 心跳"""
        if not self._kanban_manager:
            return False
        return self._kanban_manager.heartbeat(board_id, task_id, self.agent_id)

    async def complete_kanban_task(self, board_id: str, task_id: str, result: AgentResult) -> bool:
        """完成 Kanban 任务"""
        if not self._kanban_manager:
            return False
        return await self._kanban_manager.complete_task(board_id, task_id, self.agent_id, result)
