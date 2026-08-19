"""TaskDispatcher 幂等键容量上限测试

覆盖：默认容量向后兼容、超限后按 FIFO 淘汰最老的幂等键、
淘汰后集合大小不再增长、非法容量参数拒绝。
"""

import pytest

from agent_infra_orchestration.coordinator.planner import SubTask
from agent_infra_orchestration.multi_agent import (
    AgentEnvelope,
    AgentMessage,
    CollaborativeAgent,
    MessageType,
    TaskDispatcher,
)


class _EchoAgent(CollaborativeAgent):
    """测试用 stub Agent：回显任务 id"""

    async def execute(self, task: SubTask) -> str:
        return f"{self.agent_id}:{task.id}"


def _envelope(idempotency_key: str) -> AgentEnvelope:
    message = AgentMessage(
        sender_id="caller",
        message_type=MessageType.TASK_ASSIGN,
        correlation_id="corr-1",
        payload={"task_id": idempotency_key, "description": "任务"},
    )
    return AgentEnvelope(message=message, idempotency_key=idempotency_key)


def test_default_max_dedup_keys_is_backward_compatible():
    """不传容量参数时使用默认上限 10000，行为与改动前一致"""
    assert TaskDispatcher().max_dedup_keys == 10000


def test_invalid_max_dedup_keys_rejected():
    with pytest.raises(ValueError, match="max_dedup_keys"):
        TaskDispatcher(max_dedup_keys=0)


async def test_dedup_keys_fifo_eviction_when_capacity_exceeded():
    """超出容量上限后按 FIFO 淘汰最老的幂等键，最近的键仍能去重"""
    dispatcher = TaskDispatcher(max_dedup_keys=3)
    agent = _EchoAgent("worker")

    for key in ["k1", "k2", "k3"]:
        result = await dispatcher.dispatch(_envelope(key), [agent])
        assert result.message_type == MessageType.TASK_RESULT

    # 容量内的键仍被识别为重复
    assert dispatcher.is_duplicate(_envelope("k1"))
    duplicate = await dispatcher.dispatch(_envelope("k2"), [agent])
    assert duplicate.message_type == MessageType.NACK

    # 写入第 4 个键触发淘汰最老的 k1
    await dispatcher.dispatch(_envelope("k4"), [agent])
    assert not dispatcher.is_duplicate(_envelope("k1"))
    assert dispatcher.is_duplicate(_envelope("k3"))
    assert dispatcher.is_duplicate(_envelope("k4"))
    assert len(dispatcher._processed_keys) == 3


async def test_dedup_keys_never_exceed_capacity():
    """持续分发不同幂等键时集合大小不超过上限（内存不无限增长）"""
    dispatcher = TaskDispatcher(max_dedup_keys=5)
    agent = _EchoAgent("worker")
    for i in range(60):
        await dispatcher.dispatch(_envelope(f"k{i}"), [agent])
    assert len(dispatcher._processed_keys) == 5
