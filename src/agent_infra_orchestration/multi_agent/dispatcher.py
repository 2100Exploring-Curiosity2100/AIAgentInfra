"""任务分发器模块

按 Agent 能力标签匹配任务，支持 round_robin / priority / capability_match 三种
分发策略（ABC + 工厂），基于幂等键去重，并复用 TaskPlanner 的拓扑排序执行 DAG 分发
（同层无依赖任务通过 asyncio.gather 并行）。
"""

from abc import ABC, abstractmethod
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import structlog
from pydantic import Field

from ..coordinator.planner import SubTask, TaskPlan, TaskPlanner, TaskStatus
from .protocol import AgentEnvelope, AgentMessage, MessageType

logger = structlog.get_logger(__name__)

DISPATCHER_ID = "dispatcher"

DEFAULT_MAX_DEDUP_KEYS = 10000


class DispatchTask(SubTask):
    """可分发任务：在 SubTask 基础上附加能力标签与优先级"""

    required_capabilities: list[str] = Field(
        default_factory=list, description="任务所需的 Agent 能力标签"
    )
    priority: int = Field(default=0, description="任务优先级，数值越大优先级越高")


class CollaborativeAgent(ABC):
    """协作 Agent 基类：携带能力标签与优先级，供分发策略匹配"""

    def __init__(
        self,
        agent_id: str,
        capabilities: list[str] | None = None,
        priority: int = 0,
    ) -> None:
        self.agent_id = agent_id
        self.capabilities = capabilities or []
        self.priority = priority

    @abstractmethod
    async def execute(self, task: SubTask) -> Any:
        """执行分发到的任务并返回结果"""
        ...

    def state_updates(self) -> dict[str, Any]:
        """返回本 Agent 待合并的共享状态写入（字段 -> 值），默认无写入"""
        return {}


class DispatchStrategy(ABC):
    """分发策略基类"""

    name: str = "base"

    @abstractmethod
    def select_agent(
        self, task: SubTask, agents: Sequence[CollaborativeAgent]
    ) -> CollaborativeAgent:
        """从候选 Agent 中选出执行者"""
        ...

    @staticmethod
    def _ensure_agents(agents: Sequence[CollaborativeAgent]) -> None:
        if not agents:
            raise ValueError("没有可用的 Agent，无法分发任务")


class RoundRobinStrategy(DispatchStrategy):
    """轮询策略：按顺序循环选择 Agent"""

    name = "round_robin"

    def __init__(self) -> None:
        self._cursor = 0

    def select_agent(
        self, task: SubTask, agents: Sequence[CollaborativeAgent]
    ) -> CollaborativeAgent:
        self._ensure_agents(agents)
        agent = agents[self._cursor % len(agents)]
        self._cursor += 1
        return agent


class PriorityStrategy(DispatchStrategy):
    """优先级策略：选择优先级最高的 Agent"""

    name = "priority"

    def select_agent(
        self, task: SubTask, agents: Sequence[CollaborativeAgent]
    ) -> CollaborativeAgent:
        self._ensure_agents(agents)
        return max(agents, key=lambda agent: agent.priority)


class CapabilityMatchStrategy(DispatchStrategy):
    """能力匹配策略：选择能力标签完全覆盖任务需求的 Agent"""

    name = "capability_match"

    def select_agent(
        self, task: SubTask, agents: Sequence[CollaborativeAgent]
    ) -> CollaborativeAgent:
        self._ensure_agents(agents)
        required = set(getattr(task, "required_capabilities", []))
        candidates = [
            agent for agent in agents if required.issubset(set(agent.capabilities))
        ]
        if not candidates:
            raise ValueError(f"没有 Agent 具备任务 {task.id} 所需能力: {sorted(required)}")
        # 能力集合最小的候选者优先，避免占用全能 Agent
        return min(candidates, key=lambda agent: len(agent.capabilities))


_STRATEGY_FACTORIES: dict[str, Callable[[], DispatchStrategy]] = {
    "round_robin": RoundRobinStrategy,
    "priority": PriorityStrategy,
    "capability_match": CapabilityMatchStrategy,
}


def create_dispatch_strategy(name: str) -> DispatchStrategy:
    """分发策略工厂：按名称创建策略实例"""
    factory = _STRATEGY_FACTORIES.get(name)
    if factory is None:
        raise ValueError(f"未知的分发策略: {name}，可选: {sorted(_STRATEGY_FACTORIES)}")
    return factory()


class _AgentExecutionPlanner(TaskPlanner):
    """复用 TaskPlanner 的拓扑排序与 asyncio.gather 并行调度，仅重写子任务执行逻辑"""

    def __init__(self, executor: Callable[[SubTask], Awaitable[Any]]) -> None:
        super().__init__()
        self._executor = executor

    async def _execute_subtask(self, plan: TaskPlan, subtask_id: str) -> None:
        subtask = plan.subtasks[subtask_id]
        subtask.status = TaskStatus.IN_PROGRESS
        try:
            subtask.result = await self._executor(subtask)
            subtask.status = TaskStatus.COMPLETED
        except Exception as exc:
            subtask.error = str(exc)
            subtask.status = TaskStatus.FAILED
            logger.error("子任务执行失败", subtask_id=subtask_id, error=str(exc))


class TaskDispatcher:
    """任务分发器：策略化选择 Agent、幂等去重、DAG 拓扑分发

    幂等键集合有容量上限（max_dedup_keys），超限后按 FIFO 淘汰最早的键，
    避免长期运行时内存无上限增长（被淘汰的键失去去重能力）。
    """

    def __init__(
        self,
        strategy: DispatchStrategy | None = None,
        max_dedup_keys: int = DEFAULT_MAX_DEDUP_KEYS,
    ) -> None:
        if max_dedup_keys < 1:
            raise ValueError(f"max_dedup_keys 必须大于 0，当前: {max_dedup_keys}")
        self._strategy = strategy or RoundRobinStrategy()
        self._max_dedup_keys = max_dedup_keys
        # OrderedDict 充当有序集合：保留 O(1) 查重，同时支持 FIFO 淘汰
        self._processed_keys: OrderedDict[str, None] = OrderedDict()

    @property
    def strategy(self) -> DispatchStrategy:
        return self._strategy

    @property
    def max_dedup_keys(self) -> int:
        """幂等键集合的容量上限"""
        return self._max_dedup_keys

    def is_duplicate(self, envelope: AgentEnvelope) -> bool:
        """判断信封是否为已处理过的重复消息"""
        return envelope.dedup_key in self._processed_keys

    def _remember_key(self, dedup_key: str) -> None:
        """记录幂等键，超出容量上限时按 FIFO 淘汰最老的键"""
        self._processed_keys[dedup_key] = None
        while len(self._processed_keys) > self._max_dedup_keys:
            evicted, _ = self._processed_keys.popitem(last=False)
            logger.warning(
                "幂等键集合达到容量上限，淘汰最老的键",
                evicted_key=evicted,
                max_dedup_keys=self._max_dedup_keys,
            )

    async def dispatch(
        self, envelope: AgentEnvelope, agents: Sequence[CollaborativeAgent]
    ) -> AgentMessage:
        """分发单条任务消息：重复幂等键返回 NACK，否则执行并返回 TASK_RESULT"""
        message = envelope.message
        correlation = message.correlation_id or message.message_id
        if self.is_duplicate(envelope):
            logger.warning(
                "检测到重复消息，拒绝重复分发",
                dedup_key=envelope.dedup_key,
                message_id=message.message_id,
            )
            return AgentMessage(
                sender_id=DISPATCHER_ID,
                receiver_ids=[message.sender_id],
                message_type=MessageType.NACK,
                correlation_id=correlation,
                trace_id=message.trace_id,
                payload={"reason": "重复消息", "dedup_key": envelope.dedup_key},
            )
        self._remember_key(envelope.dedup_key)

        payload = message.payload
        task = DispatchTask(
            id=str(payload.get("task_id", message.message_id)),
            description=str(payload.get("description", "")),
            required_capabilities=list(payload.get("required_capabilities", [])),
            priority=message.priority,
        )
        agent = self._strategy.select_agent(task, agents)
        logger.info(
            "任务分发完成",
            task_id=task.id,
            agent_id=agent.agent_id,
            strategy=self._strategy.name,
        )
        result = await agent.execute(task)
        return AgentMessage(
            sender_id=agent.agent_id,
            receiver_ids=[message.sender_id],
            message_type=MessageType.TASK_RESULT,
            correlation_id=correlation,
            trace_id=message.trace_id,
            payload={"task_id": task.id, "result": result},
        )

    async def dispatch_dag(
        self, tasks: Sequence[DispatchTask], agents: Sequence[CollaborativeAgent]
    ) -> TaskPlan:
        """DAG 分发：按依赖拓扑排序执行，同层无依赖任务并行"""

        async def _execute(subtask: SubTask) -> Any:
            agent = self._strategy.select_agent(subtask, agents)
            logger.info(
                "DAG 子任务分发",
                task_id=subtask.id,
                agent_id=agent.agent_id,
                strategy=self._strategy.name,
            )
            return await agent.execute(subtask)

        planner = _AgentExecutionPlanner(executor=_execute)
        plan = TaskPlan(
            id=f"multi_agent_plan_{id(planner)}",
            description="多 Agent 协作 DAG 计划",
            subtasks={task.id: task for task in tasks},
        )
        planner.plans[plan.id] = plan
        return await planner.execute_plan(plan.id)
