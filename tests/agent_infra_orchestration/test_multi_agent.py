"""多 Agent 编排引擎与通信协议测试

覆盖：协议模型校验、三种分发策略、幂等去重、状态合并冲突检测、
三种冲突消解策略（含平票 escalate）、DAG 协作端到端（依赖顺序 + 并行层）。
"""

import asyncio
from typing import Any

import pytest
from pydantic import ValidationError

from agent_infra_orchestration.coordinator.planner import SubTask, TaskStatus
from agent_infra_orchestration.multi_agent import (
    AgentEnvelope,
    AgentMessage,
    CapabilityMatchStrategy,
    CollaborativeAgent,
    DispatchTask,
    LastWriteWinsResolver,
    MessageType,
    MultiAgentOrchestrator,
    PriorityResolver,
    PriorityStrategy,
    RoundRobinStrategy,
    StateConflict,
    StateCoordinator,
    TaskDispatcher,
    VotingResolver,
    create_dispatch_strategy,
)


class StubAgent(CollaborativeAgent):
    """测试用 stub Agent：记录执行轨迹与并发度，不依赖外部服务"""

    def __init__(
        self,
        agent_id: str,
        capabilities: list[str] | None = None,
        priority: int = 0,
        state: dict[str, Any] | None = None,
        tracker: dict[str, Any] | None = None,
        delay: float = 0.0,
    ) -> None:
        super().__init__(agent_id, capabilities, priority)
        self.executed: list[str] = []
        self._state = state or {}
        self._tracker = tracker
        self._delay = delay

    async def execute(self, task: SubTask) -> str:
        if self._tracker is not None:
            self._tracker["active"] += 1
            self._tracker["max_active"] = max(
                self._tracker["max_active"], self._tracker["active"]
            )
            self._tracker["order"].append(task.id)
        if self._delay > 0:
            await asyncio.sleep(self._delay)
        self.executed.append(task.id)
        if self._tracker is not None:
            self._tracker["active"] -= 1
        return f"{self.agent_id}:{task.id}"

    def state_updates(self) -> dict[str, Any]:
        return dict(self._state)


def make_envelope(
    task_id: str = "t1",
    correlation_id: str = "corr-1",
    idempotency_key: str = "idem-1",
) -> AgentEnvelope:
    message = AgentMessage(
        sender_id="leader",
        message_type=MessageType.TASK_ASSIGN,
        correlation_id=correlation_id,
        payload={"task_id": task_id, "description": "测试任务"},
    )
    return AgentEnvelope(message=message, idempotency_key=idempotency_key)


# ---------- 协议模型 ----------


def test_agent_message_required_fields():
    """sender_id 与 message_type 为必填字段"""
    with pytest.raises(ValidationError):
        AgentMessage()  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        AgentMessage(sender_id="a")  # type: ignore[call-arg]


def test_agent_message_defaults():
    msg = AgentMessage(sender_id="a", message_type=MessageType.HEARTBEAT)
    assert msg.message_id
    assert msg.receiver_ids == []
    assert msg.payload == {}
    assert msg.correlation_id is None
    assert msg.trace_id is None
    assert msg.priority == 0
    assert msg.ttl_seconds is None
    assert msg.created_at.tzinfo is not None
    assert msg.is_expired() is False
    # 两条消息的 message_id 不重复
    msg2 = AgentMessage(sender_id="a", message_type=MessageType.HEARTBEAT)
    assert msg.message_id != msg2.message_id


def test_agent_envelope_dedup_key():
    envelope = make_envelope(correlation_id="corr-x", idempotency_key="idem-x")
    assert envelope.dedup_key == "corr-x:idem-x"
    # correlation_id 缺省时回退到 message_id
    msg = AgentMessage(sender_id="a", message_type=MessageType.TASK_ASSIGN)
    envelope2 = AgentEnvelope(message=msg, idempotency_key="k")
    assert envelope2.dedup_key == f"{msg.message_id}:k"


# ---------- 分发策略 ----------


def test_round_robin_strategy_cycles():
    strategy = RoundRobinStrategy()
    agents = [StubAgent("a1"), StubAgent("a2"), StubAgent("a3")]
    task = DispatchTask(id="t", description="任务")
    selected = [strategy.select_agent(task, agents).agent_id for _ in range(6)]
    assert selected == ["a1", "a2", "a3", "a1", "a2", "a3"]


def test_priority_strategy_picks_highest():
    strategy = PriorityStrategy()
    agents = [StubAgent("low", priority=1), StubAgent("high", priority=9)]
    task = DispatchTask(id="t", description="任务")
    assert strategy.select_agent(task, agents).agent_id == "high"


def test_capability_match_strategy():
    strategy = CapabilityMatchStrategy()
    agents = [
        StubAgent("coder", capabilities=["code"]),
        StubAgent("all_rounder", capabilities=["code", "review", "deploy"]),
    ]
    task = DispatchTask(id="t", description="任务", required_capabilities=["code"])
    # 能力集合最小的候选者优先
    assert strategy.select_agent(task, agents).agent_id == "coder"

    task2 = DispatchTask(id="t2", description="任务", required_capabilities=["deploy"])
    assert strategy.select_agent(task2, agents).agent_id == "all_rounder"

    task3 = DispatchTask(id="t3", description="任务", required_capabilities=["design"])
    with pytest.raises(ValueError):
        strategy.select_agent(task3, agents)


def test_strategy_factory():
    assert isinstance(create_dispatch_strategy("round_robin"), RoundRobinStrategy)
    assert isinstance(create_dispatch_strategy("priority"), PriorityStrategy)
    assert isinstance(create_dispatch_strategy("capability_match"), CapabilityMatchStrategy)
    with pytest.raises(ValueError):
        create_dispatch_strategy("unknown")


def test_strategy_rejects_empty_agents():
    task = DispatchTask(id="t", description="任务")
    with pytest.raises(ValueError):
        RoundRobinStrategy().select_agent(task, [])


# ---------- 幂等去重 ----------


async def test_dispatch_idempotency_dedup():
    dispatcher = TaskDispatcher()
    agent = StubAgent("worker")
    envelope = make_envelope()

    first = await dispatcher.dispatch(envelope, [agent])
    assert first.message_type == MessageType.TASK_RESULT
    assert first.sender_id == "worker"
    assert first.payload["result"] == "worker:t1"

    # 同 idempotency_key 只分发一次，第二次返回 NACK
    duplicate = AgentEnvelope(message=make_envelope().message, idempotency_key="idem-1")
    second = await dispatcher.dispatch(duplicate, [agent])
    assert second.message_type == MessageType.NACK
    assert agent.executed == ["t1"]

    # 不同幂等键的消息可正常分发
    third = await dispatcher.dispatch(
        make_envelope(task_id="t2", idempotency_key="idem-2"), [agent]
    )
    assert third.message_type == MessageType.TASK_RESULT
    assert agent.executed == ["t1", "t2"]


# ---------- 状态合并与冲突检测 ----------


def test_write_field_increments_logical_clock():
    coordinator = StateCoordinator()
    first = coordinator.write_field("score", 1, "a1")
    second = coordinator.write_field("score", 2, "a2")
    assert (first.version, second.version) == (1, 2)
    assert second.writer_id == "a2"
    assert coordinator.snapshot() == {"score": 2}


def test_merge_states_detects_concurrent_writes():
    coordinator = StateCoordinator()
    coordinator.write_field("summary", "旧值", "a0")
    conflicts = coordinator.merge_states(
        {
            "a1": {"summary": "值1", "own": "x"},
            "a2": {"summary": "值2"},
        }
    )
    assert len(conflicts) == 1
    conflict = conflicts[0]
    assert conflict.field == "summary"
    assert set(conflict.writers) == {"a1", "a2"}
    assert set(conflict.values) == {"值1", "值2"}
    assert conflict.versions == [2, 2]
    # 冲突字段未被应用，无冲突字段正常应用
    assert coordinator.snapshot() == {"summary": "旧值", "own": "x"}


def test_merge_states_same_value_no_conflict():
    coordinator = StateCoordinator()
    conflicts = coordinator.merge_states({"a1": {"flag": True}, "a2": {"flag": True}})
    assert conflicts == []
    assert coordinator.snapshot() == {"flag": True}


# ---------- 冲突消解 ----------


def make_conflict(values: list[Any] | None = None) -> StateConflict:
    values = values if values is not None else ["v1", "v2"]
    writers = [f"a{i + 1}" for i in range(len(values))]
    return StateConflict(
        field="summary", writers=writers, values=values, versions=[2] * len(values)
    )


async def test_last_write_wins_resolver():
    resolution = await LastWriteWinsResolver().resolve(make_conflict())
    assert resolution.winner_id == "a2"
    assert resolution.value == "v2"
    assert resolution.strategy == "last_write_wins"


async def test_priority_resolver():
    resolver = PriorityResolver(priorities={"a1": 10, "a2": 1})
    resolution = await resolver.resolve(make_conflict())
    assert resolution.winner_id == "a1"
    assert resolution.value == "v1"
    assert resolution.strategy == "priority"


async def test_voting_resolver_majority():
    resolver = VotingResolver()
    resolution = await resolver.resolve(make_conflict(values=["x", "y", "x"]))
    assert resolution.value == "x"
    assert resolution.winner_id == "a1"
    assert resolution.strategy == "voting"


async def test_voting_resolver_tie_calls_escalate():
    called: list[StateConflict] = []

    async def escalate(conflict: StateConflict) -> tuple[str, Any]:
        called.append(conflict)
        return "arbiter", "仲裁值"

    resolver = VotingResolver(escalate=escalate)
    resolution = await resolver.resolve(make_conflict(values=["x", "y"]))
    assert len(called) == 1
    assert resolution.winner_id == "arbiter"
    assert resolution.value == "仲裁值"


async def test_voting_resolver_tie_without_escalate_falls_back():
    resolver = VotingResolver()
    resolution = await resolver.resolve(make_conflict(values=["x", "y"]))
    # 平票且无 escalate 回调时回退为最后写入胜出
    assert resolution.winner_id == "a2"
    assert resolution.value == "y"


# ---------- DAG 协作端到端 ----------


async def test_run_collaboration_dag_end_to_end():
    tracker: dict[str, Any] = {"active": 0, "max_active": 0, "order": []}
    agents = [
        StubAgent("a1", tracker=tracker, delay=0.05, state={"summary": "a1 的结论"}),
        StubAgent("a2", tracker=tracker, delay=0.05, state={"summary": "a2 的结论"}),
    ]
    tasks = [
        DispatchTask(id="research", description="调研"),
        DispatchTask(id="draft", description="起草", dependencies=["research"]),
        DispatchTask(id="review", description="评审", dependencies=["research"]),
        DispatchTask(id="publish", description="发布", dependencies=["draft", "review"]),
    ]

    orchestrator = MultiAgentOrchestrator()
    result = await orchestrator.run_collaboration(tasks, agents)

    # 所有任务完成且有结果
    assert result.status == TaskStatus.COMPLETED
    assert set(result.task_results) == {"research", "draft", "review", "publish"}
    assert all(status == TaskStatus.COMPLETED for status in result.task_statuses.values())
    assert all(res is not None for res in result.task_results.values())

    # 依赖顺序：research 最先，publish 最后
    order = tracker["order"]
    assert order[0] == "research"
    assert order[-1] == "publish"
    assert set(order[1:3]) == {"draft", "review"}
    # 同层无依赖任务并行执行（draft 与 review 并发度 >= 2）
    assert tracker["max_active"] >= 2

    # 状态合并检测到并发写入冲突，默认 LastWriteWins 消解
    assert len(result.conflicts) == 1
    assert result.conflicts[0].field == "summary"
    assert len(result.resolutions) == 1
    assert result.resolutions[0].strategy == "last_write_wins"
    assert result.final_state["summary"] == "a2 的结论"


async def test_run_collaboration_with_custom_components():
    """自定义能力匹配策略 + 优先级消解器的协作路径"""
    agents = [
        StubAgent("coder", capabilities=["code"], state={"owner": "coder"}),
        StubAgent("writer", capabilities=["write"], state={"owner": "writer"}),
    ]
    tasks = [
        DispatchTask(id="impl", description="实现", required_capabilities=["code"]),
        DispatchTask(
            id="doc",
            description="写文档",
            dependencies=["impl"],
            required_capabilities=["write"],
        ),
    ]
    orchestrator = MultiAgentOrchestrator(
        dispatcher=TaskDispatcher(strategy=create_dispatch_strategy("capability_match")),
        resolver=PriorityResolver(priorities={"coder": 10, "writer": 1}),
    )
    result = await orchestrator.run_collaboration(tasks, agents)

    # 按能力标签分发到对应 Agent
    assert result.task_results["impl"] == "coder:impl"
    assert result.task_results["doc"] == "writer:doc"
    # owner 字段冲突由优先级消解器判定 coder 胜出
    assert result.final_state["owner"] == "coder"
    assert result.resolutions[0].winner_id == "coder"
