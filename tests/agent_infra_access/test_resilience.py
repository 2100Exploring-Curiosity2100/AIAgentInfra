"""下游韧性（超时 + 熔断）单元测试"""
import asyncio
from uuid import uuid4

import pytest
from agent_infra_access.models import ChannelType, Message, MessageRole
from agent_infra_access.routing.circuit_breaker import (
    CircuitBreaker,
    CircuitOpenError,
    ResilientDownstream,
)
from agent_infra_access.routing.engine import DownstreamService


class _FakeDownstream(DownstreamService):
    def __init__(self, fail: bool = False, delay: float = 0.0):
        self.fail = fail
        self.delay = delay

    async def process_message(self, message, agent_id, metadata):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("boom")
        return Message(
            session_id=message.session_id,
            role=MessageRole.ASSISTANT,
            content="ok",
        )


def _msg() -> Message:
    return Message(session_id=uuid4(), role=MessageRole.USER, content="hi")


def test_circuit_breaker_opens_after_threshold():
    async def run():
        cb = CircuitBreaker(failure_threshold=3, recovery_seconds=10)
        rd = ResilientDownstream(_FakeDownstream(fail=True), breaker=cb)
        for _ in range(3):
            with pytest.raises(RuntimeError):
                await rd.process_message(_msg(), "a", {})
        assert cb.state.value == "open"
        with pytest.raises(CircuitOpenError):
            await rd.process_message(_msg(), "a", {})

    asyncio.run(run())


def test_circuit_breaker_recovers_after_window():
    async def run():
        cb = CircuitBreaker(failure_threshold=2, recovery_seconds=0)
        # 先失败两次进入 OPEN
        rd_fail = ResilientDownstream(_FakeDownstream(fail=True), breaker=cb)
        for _ in range(2):
            with pytest.raises(RuntimeError):
                await rd_fail.process_message(_msg(), "a", {})
        assert cb.state.value == "open"
        # 恢复窗口=0：半开试探成功 -> 关闭
        rd_ok = ResilientDownstream(_FakeDownstream(fail=False), breaker=cb)
        out = await rd_ok.process_message(_msg(), "a", {})
        assert out.content == "ok"
        assert cb.state.value == "closed"

    asyncio.run(run())


def test_resilient_downstream_timeout():
    async def run():
        rd = ResilientDownstream(_FakeDownstream(delay=0.3), timeout=0.05)
        with pytest.raises(asyncio.TimeoutError):
            await rd.process_message(_msg(), "a", {})

    asyncio.run(run())


def test_resilient_downstream_success():
    async def run():
        rd = ResilientDownstream(_FakeDownstream(), timeout=1.0)
        out = await rd.process_message(_msg(), "a", {})
        assert out.content == "ok"

    asyncio.run(run())
