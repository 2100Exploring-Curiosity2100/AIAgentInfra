"""AgentRuntime 运行时测试

覆盖：注册/启动/停止、心跳超时僵尸回收、崩溃自动重启（含超过最大重试后置 failed）、
状态快照与恢复（内存实现）、on_start/on_stop 钩子调用。全部使用内存实现。
"""

import asyncio
from typing import Any

import pytest

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.models import AgentType, TaskDefinition
from agent_infra_agent.runtime import (
    AgentRuntime,
    AgentRuntimeConfig,
    AgentStateSnapshot,
    InMemoryAgentStateStore,
    RuntimeAgentStatus,
    RuntimeContext,
    create_agent_runtime,
    create_agent_state_store,
)


class DummyAgent(BaseAgent):
    """测试用 Agent，记录生命周期钩子调用次数"""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.on_start_calls = 0
        self.on_stop_calls = 0

    @property
    def agent_type(self) -> AgentType:
        return AgentType.GENERAL

    async def _process(self, task: TaskDefinition) -> Any:
        return "ok"

    async def on_start(self) -> None:
        self.on_start_calls += 1

    async def on_stop(self) -> None:
        self.on_stop_calls += 1


class TestRuntimeLifecycle:
    """注册/启动/停止/重启基本流程测试"""

    @pytest.mark.asyncio
    async def test_register_start_stop(self):
        runtime = AgentRuntime()
        agent = DummyAgent()
        runtime.register(agent)

        info = runtime.get_info(agent.agent_id)
        assert info.status == RuntimeAgentStatus.REGISTERED

        await runtime.start(agent.agent_id)
        info = runtime.get_info(agent.agent_id)
        assert info.status == RuntimeAgentStatus.RUNNING
        assert info.last_heartbeat is not None

        await runtime.stop(agent.agent_id)
        info = runtime.get_info(agent.agent_id)
        assert info.status == RuntimeAgentStatus.STOPPED

    @pytest.mark.asyncio
    async def test_register_duplicate_raises(self):
        runtime = AgentRuntime()
        agent = DummyAgent()
        runtime.register(agent)
        with pytest.raises(ValueError):
            runtime.register(agent)

    @pytest.mark.asyncio
    async def test_start_stop_all(self):
        runtime = AgentRuntime()
        agents = [DummyAgent(), DummyAgent()]
        for agent in agents:
            runtime.register(agent)

        await runtime.start()
        assert all(
            info.status == RuntimeAgentStatus.RUNNING for info in runtime.list_agents()
        )

        await runtime.stop()
        assert all(
            info.status == RuntimeAgentStatus.STOPPED for info in runtime.list_agents()
        )
        # 优雅关停：每个 Agent 的 on_stop 均被调用
        assert all(agent.on_stop_calls == 1 for agent in agents)

    @pytest.mark.asyncio
    async def test_restart(self):
        runtime = AgentRuntime()
        agent = DummyAgent()
        runtime.register(agent)
        await runtime.start(agent.agent_id)
        await runtime.restart(agent.agent_id)

        info = runtime.get_info(agent.agent_id)
        assert info.status == RuntimeAgentStatus.RUNNING
        assert agent.on_start_calls == 2
        assert agent.on_stop_calls == 1

    @pytest.mark.asyncio
    async def test_unregistered_agent_raises(self):
        runtime = AgentRuntime()
        with pytest.raises(KeyError):
            runtime.get_info("不存在的agent")


class TestLifecycleHooks:
    """on_start/on_stop 钩子调用测试"""

    @pytest.mark.asyncio
    async def test_hooks_called(self):
        runtime = AgentRuntime()
        agent = DummyAgent()
        runtime.register(agent)

        await runtime.start(agent.agent_id)
        assert agent.on_start_calls == 1
        assert agent.on_stop_calls == 0

        await runtime.stop(agent.agent_id)
        assert agent.on_stop_calls == 1

    @pytest.mark.asyncio
    async def test_runtime_context_injected(self):
        context = RuntimeContext(session_id="sess-1")
        runtime = create_agent_runtime(context=context)
        agent = DummyAgent()
        runtime.register(agent)

        assert agent.runtime_context is not None
        assert agent.runtime_context.session_id == "sess-1"


class TestHeartbeatZombie:
    """心跳超时与僵尸回收测试"""

    @pytest.mark.asyncio
    async def test_zombie_detected_and_recycled(self):
        config = AgentRuntimeConfig(heartbeat_interval=0.01, heartbeat_timeout=0.05)
        runtime = AgentRuntime(config=config)
        agent = DummyAgent()
        runtime.register(agent)
        await runtime.start(agent.agent_id)

        # 超过心跳超时不上报心跳，判定为僵尸并自动重启回收
        await asyncio.sleep(0.1)
        zombies = await runtime.check_zombies()
        assert agent.agent_id in zombies

        info = runtime.get_info(agent.agent_id)
        assert info.status == RuntimeAgentStatus.RUNNING
        assert info.restart_count == 1

    @pytest.mark.asyncio
    async def test_heartbeat_keeps_agent_alive(self):
        config = AgentRuntimeConfig(heartbeat_interval=0.01, heartbeat_timeout=0.05)
        runtime = AgentRuntime(config=config)
        agent = DummyAgent()
        runtime.register(agent)
        await runtime.start(agent.agent_id)

        await asyncio.sleep(0.03)
        runtime.heartbeat(agent.agent_id)
        zombies = await runtime.check_zombies()
        assert zombies == []
        assert runtime.get_info(agent.agent_id).status == RuntimeAgentStatus.RUNNING

    @pytest.mark.asyncio
    async def test_stopped_agent_not_zombie(self):
        config = AgentRuntimeConfig(heartbeat_timeout=0.01)
        runtime = AgentRuntime(config=config)
        agent = DummyAgent()
        runtime.register(agent)
        await runtime.start(agent.agent_id)
        await runtime.stop(agent.agent_id)

        await asyncio.sleep(0.03)
        zombies = await runtime.check_zombies()
        assert zombies == []


class TestCrashRestart:
    """崩溃自动重启测试"""

    @pytest.mark.asyncio
    async def test_crash_auto_restart(self):
        config = AgentRuntimeConfig(max_restart_attempts=3)
        runtime = AgentRuntime(config=config)
        agent = DummyAgent()
        runtime.register(agent)
        await runtime.start(agent.agent_id)

        await runtime.report_crash(agent.agent_id, error="模拟崩溃")
        info = runtime.get_info(agent.agent_id)
        assert info.status == RuntimeAgentStatus.RUNNING
        assert info.restart_count == 1

    @pytest.mark.asyncio
    async def test_crash_exceeds_max_attempts_failed(self):
        config = AgentRuntimeConfig(max_restart_attempts=2)
        runtime = AgentRuntime(config=config)
        agent = DummyAgent()
        runtime.register(agent)
        await runtime.start(agent.agent_id)

        # 前两次崩溃自动重启，第三次超过最大重试次数置为 failed
        await runtime.report_crash(agent.agent_id)
        await runtime.report_crash(agent.agent_id)
        assert runtime.get_info(agent.agent_id).status == RuntimeAgentStatus.RUNNING

        await runtime.report_crash(agent.agent_id)
        info = runtime.get_info(agent.agent_id)
        assert info.status == RuntimeAgentStatus.FAILED
        assert info.restart_count == 2


class TestStateStore:
    """状态快照与恢复测试（内存实现）"""

    @pytest.mark.asyncio
    async def test_in_memory_store_save_load(self):
        store = InMemoryAgentStateStore()
        snapshot = AgentStateSnapshot(agent_id="a1", status="running", state={"step": 3})
        await store.save(snapshot)

        assert await store.exists("a1")
        loaded = await store.load("a1")
        assert loaded is not None
        assert loaded.state == {"step": 3}

        await store.delete("a1")
        assert not await store.exists("a1")
        assert await store.load("a1") is None

    @pytest.mark.asyncio
    async def test_runtime_snapshot_restore(self):
        store = InMemoryAgentStateStore()
        runtime = AgentRuntime(state_store=store)
        agent = DummyAgent()
        runtime.register(agent)
        await runtime.start(agent.agent_id)

        await runtime.snapshot(agent.agent_id, {"progress": 42})
        restored = await runtime.restore(agent.agent_id)
        assert restored is not None
        assert restored.agent_id == agent.agent_id
        assert restored.state == {"progress": 42}
        assert restored.status == RuntimeAgentStatus.RUNNING.value

    @pytest.mark.asyncio
    async def test_restore_without_store_returns_none(self):
        runtime = AgentRuntime()
        agent = DummyAgent()
        runtime.register(agent)
        assert await runtime.restore(agent.agent_id) is None

    def test_factory_default_memory(self):
        store = create_agent_state_store()
        assert isinstance(store, InMemoryAgentStateStore)


class TestMonitoring:
    """后台僵尸检测轮询任务测试"""

    @pytest.mark.asyncio
    async def test_monitor_loop_recycles_zombie(self):
        config = AgentRuntimeConfig(
            heartbeat_timeout=0.02, zombie_check_interval=0.02
        )
        runtime = AgentRuntime(config=config)
        agent = DummyAgent()
        runtime.register(agent)
        await runtime.start(agent.agent_id)

        await runtime.start_monitoring()
        await asyncio.sleep(0.1)
        await runtime.stop_monitoring()

        info = runtime.get_info(agent.agent_id)
        assert info.restart_count >= 1
