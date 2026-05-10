import pytest

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.config import AgentSettings
from agent_infra_agent.models import (
    AgentConfig,
    AgentContext,
    AgentResult,
    AgentStatus,
    AgentType,
    PBCTaskStatus,
    TaskDefinition,
)
from agent_infra_agent.registry import AgentRegistry
from agent_infra_agent.sub_agents.code_agent import CodeAgent
from agent_infra_agent.sub_agents.data import DataAgent
from agent_infra_agent.sub_agents.dispatcher import SubAgentDispatcher
from agent_infra_agent.sub_agents.ops import OpsAgent
from agent_infra_agent.sub_agents.research import ResearchAgent


class TestAgentSettings:
    """Agent 配置测试"""

    def test_default_settings(self):
        settings = AgentSettings()
        assert settings.DEFAULT_TYPE == "general"
        assert settings.MAX_RETRIES == 3
        assert settings.TIMEOUT == 300
        assert settings.EVOLUTION_ENABLED is True
        assert settings.PBC_ENABLED is True
        assert settings.EVOLUTION_MAX_EXPERIENCES == 1000
        assert settings.EVOLUTION_LEARNING_INTERVAL == 10
        assert settings.PBC_MAX_FIX_ITERATIONS == 3
        assert settings.LOG_LEVEL == "INFO"
        assert settings.SERVICE_NAME == "agent-infra-agent"

    def test_settings_env_vars(self, monkeypatch):
        monkeypatch.setenv("AGENT_DEFAULT_TYPE", "code")
        monkeypatch.setenv("AGENT_MAX_RETRIES", "5")
        monkeypatch.setenv("AGENT_TIMEOUT", "600")
        settings = AgentSettings()
        assert settings.DEFAULT_TYPE == "code"
        assert settings.MAX_RETRIES == 5
        assert settings.TIMEOUT == 600


class TestBaseAgentLifecycle:
    """BaseAgent 生命周期测试"""

    @pytest.fixture
    def agent(self):
        """创建测试用的 Agent 实例"""
        config = AgentConfig(agent_type=AgentType.RESEARCH, name="测试研究Agent")
        return ResearchAgent(config=config)

    @pytest.mark.asyncio
    async def test_initialize(self, agent):
        await agent.initialize()
        assert agent.status == AgentStatus.IDLE

    @pytest.mark.asyncio
    async def test_execute(self, agent):
        await agent.initialize()
        task = TaskDefinition(
            task_type=AgentType.RESEARCH,
            description="研究AI技术趋势",
        )
        result = await agent.execute(task)
        assert result.status == AgentStatus.COMPLETED
        assert result.output is not None
        assert result.duration_ms >= 0

    @pytest.mark.asyncio
    async def test_shutdown(self, agent):
        await agent.initialize()
        await agent.shutdown()
        assert agent.status == AgentStatus.IDLE
        assert agent.context is None

    @pytest.mark.asyncio
    async def test_full_lifecycle(self, agent):
        """测试完整的生命周期：初始化 -> 执行 -> 关闭"""
        await agent.initialize()
        assert agent.status == AgentStatus.IDLE

        task = TaskDefinition(
            task_type=AgentType.RESEARCH,
            description="研究测试",
        )
        result = await agent.execute(task)
        assert result.status == AgentStatus.COMPLETED

        await agent.shutdown()
        assert agent.status == AgentStatus.IDLE


class TestAgentContextIsolation:
    """Agent 上下文隔离测试"""

    @pytest.mark.asyncio
    async def test_context_isolation_between_agents(self):
        """不同 Agent 实例的上下文应该隔离"""
        config1 = AgentConfig(agent_type=AgentType.RESEARCH, name="研究Agent1")
        config2 = AgentConfig(agent_type=AgentType.CODE, name="代码Agent2")

        agent1 = ResearchAgent(config=config1)
        agent2 = CodeAgent(config=config2)

        ctx1 = agent1.create_context(session_id="session-1")
        ctx2 = agent2.create_context(session_id="session-2")

        # 修改一个上下文不应影响另一个
        ctx1.messages.append({"role": "user", "content": "研究请求"})
        ctx2.messages.append({"role": "user", "content": "代码请求"})

        assert len(agent1.context.messages) == 1
        assert len(agent2.context.messages) == 1
        assert agent1.context.messages[0]["content"] == "研究请求"
        assert agent2.context.messages[0]["content"] == "代码请求"
        assert agent1.context.context_id != agent2.context.context_id

    @pytest.mark.asyncio
    async def test_create_context_overwrite(self):
        """创建新上下文会覆盖旧上下文"""
        config = AgentConfig(agent_type=AgentType.RESEARCH)
        agent = ResearchAgent(config=config)

        ctx1 = agent.create_context(session_id="session-1")
        ctx1.messages.append({"content": "旧消息"})

        ctx2 = agent.create_context(session_id="session-2")
        assert agent.context.context_id == ctx2.context_id
        assert len(agent.context.messages) == 0


class TestAgentRegistry:
    """Agent 注册表测试"""

    def test_register_and_list(self):
        registry = AgentRegistry()
        registry.register(ResearchAgent, AgentType.RESEARCH)
        registry.register(CodeAgent, AgentType.CODE)

        types = registry.list()
        assert AgentType.RESEARCH in types
        assert AgentType.CODE in types

    def test_get_agent(self):
        registry = AgentRegistry()
        registry.register(ResearchAgent, AgentType.RESEARCH)

        agent = registry.get(AgentType.RESEARCH)
        assert agent is not None
        assert isinstance(agent, ResearchAgent)

    def test_get_unregistered_returns_none(self):
        registry = AgentRegistry()
        agent = registry.get(AgentType.DATA)
        assert agent is None

    def test_create_agent(self):
        registry = AgentRegistry()
        registry.register(CodeAgent, AgentType.CODE)

        config = AgentConfig(agent_type=AgentType.CODE, name="自定义代码Agent")
        agent = registry.create_agent(AgentType.CODE, config=config)
        assert isinstance(agent, CodeAgent)
        assert agent.config.name == "自定义代码Agent"

    def test_create_unregistered_raises(self):
        registry = AgentRegistry()
        with pytest.raises(ValueError, match="未注册的 Agent 类型"):
            registry.create_agent(AgentType.OPS)

    def test_get_returns_singleton(self):
        """get 方法应返回同一实例"""
        registry = AgentRegistry()
        registry.register(ResearchAgent, AgentType.RESEARCH)

        agent1 = registry.get(AgentType.RESEARCH)
        agent2 = registry.get(AgentType.RESEARCH)
        assert agent1 is agent2


class TestSubAgentDispatcher:
    """子 Agent 调度器测试"""

    @pytest.mark.asyncio
    async def test_dispatch_research_task(self):
        dispatcher = SubAgentDispatcher()
        task = TaskDefinition(
            task_type=AgentType.RESEARCH,
            description="研究测试",
        )
        result = await dispatcher.dispatch(task)
        assert result.status == AgentStatus.COMPLETED
        assert result.output is not None

    @pytest.mark.asyncio
    async def test_dispatch_code_task(self):
        dispatcher = SubAgentDispatcher()
        task = TaskDefinition(
            task_type=AgentType.CODE,
            description="编写代码",
        )
        result = await dispatcher.dispatch(task)
        assert result.status == AgentStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_dispatch_ops_task(self):
        dispatcher = SubAgentDispatcher()
        task = TaskDefinition(
            task_type=AgentType.OPS,
            description="监控服务",
        )
        result = await dispatcher.dispatch(task)
        assert result.status == AgentStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_dispatch_data_task(self):
        dispatcher = SubAgentDispatcher()
        task = TaskDefinition(
            task_type=AgentType.DATA,
            description="数据分析",
        )
        result = await dispatcher.dispatch(task)
        assert result.status == AgentStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_dispatch_parallel(self):
        dispatcher = SubAgentDispatcher()
        tasks = [
            TaskDefinition(task_type=AgentType.RESEARCH, description="研究1"),
            TaskDefinition(task_type=AgentType.CODE, description="代码1"),
        ]
        results = await dispatcher.dispatch_parallel(tasks)
        assert len(results) == 2
        for r in results:
            assert r.status == AgentStatus.COMPLETED


class TestPBCWorkflow:
    """PBC 工作流基本流程测试"""

    @pytest.mark.asyncio
    async def test_pbc_workflow_execute(self):
        from agent_infra_agent.pbc.workflow import PBCWorkflow

        workflow = PBCWorkflow()
        plan = await workflow.execute("构建API接口")
        assert plan is not None
        assert plan.task_description == "构建API接口"
        assert len(plan.subtasks) > 0
        assert plan.status == "completed"

    @pytest.mark.asyncio
    async def test_pbc_planner(self):
        from agent_infra_agent.pbc.planner import Planner

        planner = Planner()
        plan = await planner.plan("数据处理功能")
        assert plan.task_description == "数据处理功能"
        assert len(plan.subtasks) > 0

    @pytest.mark.asyncio
    async def test_pbc_builder(self):
        from agent_infra_agent.pbc.builder import Builder
        from agent_infra_agent.models import PBCTask

        builder = Builder()
        subtask = PBCTask(description="实现核心功能")

        subtask = await builder.write_test(subtask)
        assert subtask.test_code is not None
        assert subtask.status == PBCTaskStatus.TESTING

        subtask = await builder.write_code(subtask)
        assert subtask.impl_code is not None
        assert subtask.status == PBCTaskStatus.BUILDING

        passed = await builder.verify_test(subtask)
        assert passed is True

    @pytest.mark.asyncio
    async def test_pbc_critic(self):
        from agent_infra_agent.pbc.critic import Critic
        from agent_infra_agent.models import PBCTask

        critic = Critic()
        subtask = PBCTask(
            description="实现功能",
            test_code="def test_func(): assert True",
            impl_code="def func(): return True",
        )

        review = await critic.review(subtask)
        assert "quality_score" in review
        assert "approved" in review

        bugs = await critic.detect_bugs(subtask)
        assert isinstance(bugs, list)
