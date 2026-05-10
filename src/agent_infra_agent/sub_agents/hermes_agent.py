from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional

import structlog

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.config import AgentSettings
from agent_infra_agent.models import (
    AgentType, TaskDefinition, AgentResult, TodoItem, TodoStatus, HermesAgentConfig
)
from agent_infra_agent.evolution.engine import EvolutionEngine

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
    - Kanban 协作：多代理看板协作（v0.13.0）
    - 目标锁定：/goal 机制保持聚焦（v0.13.0）
    - 主动记忆：对话前自动召回相关记忆
    """

    def __init__(self, config: Optional[HermesAgentConfig] = None, settings: Optional[AgentSettings] = None):
        hermes_config = config or HermesAgentConfig(
            agent_id="hermes_default",
            agent_type=AgentType.HERMES,
            name="HermesAgent",
            description="融合自我进化能力的专业子代理",
        )
        super().__init__(config=hermes_config, settings=settings)
        self._hermes_config = hermes_config
        self._evolution_engine: Optional[EvolutionEngine] = None
        self._dispatcher: Optional["SubAgentDispatcher"] = None
        self._todos: List[TodoItem] = []
        self._session_records: List[Dict[str, Any]] = []
        self._kanban_manager: Optional[Any] = None
        self._goal_manager: Optional[Any] = None
        self._active_memory: Optional[Any] = None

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
            from agent_infra_agent.kanban import KanbanManager, HeartbeatConfig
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
            from agent_infra_capability.memory.active_memory import ActiveMemoryEngine, ActiveMemoryConfig, RecallMode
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

    async def shutdown(self) -> None:
        """关闭 HermesAgent"""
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
            session_context = await self._evolution_engine.search_sessions(description, agent_id=self.agent_id, limit=3)

        todos = self.write_todos(description)

        result = {
            "task_id": task.task_id,
            "description": description,
            "relevant_skills": [s.get("skill_id", s.get("name", "unknown")) for s in relevant_skills],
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
                task={"task_id": task.task_id, "description": description, "type": task.task_type.value},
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

    def write_todos(self, task_description: str) -> List[TodoItem]:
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

    async def delegate_task(self, task_type: AgentType, description: str, input_data: Optional[Dict] = None) -> Optional[AgentResult]:
        """子代理委派工具"""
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
        result = await self._dispatcher.dispatch(sub_task)
        return result

    async def search_sessions(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """搜索历史会话记录"""
        if self._evolution_engine:
            return await self._evolution_engine.search_sessions(query, agent_id=self.agent_id, limit=limit)
        return []

    def get_todos(self) -> List[TodoItem]:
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
        """记录会话到历史"""
        self._session_records.append({
            "task_id": task.task_id,
            "description": task.description,
            "result_summary": str(result)[:200] if result else "",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    async def set_goal(self, description: str, max_turns: int = 50) -> Optional[Any]:
        """设置目标（/goal 命令）"""
        if not self._goal_manager:
            self._logger.warning("目标管理器未启用")
            return None
        return self._goal_manager.set_goal(description, max_turns=max_turns)

    async def advance_goal(self) -> Dict[str, Any]:
        """推进目标轮次"""
        if not self._goal_manager:
            return {"status": "no_goal", "message": "目标管理器未启用"}
        return self._goal_manager.advance_turn()

    async def complete_goal(self, goal_id: Optional[str] = None) -> bool:
        """完成目标"""
        if not self._goal_manager:
            return False
        return self._goal_manager.complete_goal(goal_id)

    async def claim_kanban_task(self, board_id: str) -> Optional[Any]:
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
