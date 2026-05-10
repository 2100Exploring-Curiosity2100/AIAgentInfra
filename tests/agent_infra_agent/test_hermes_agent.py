import pytest
from unittest.mock import AsyncMock, MagicMock, patch

try:
    from agent_infra_agent.sub_agents.hermes_agent import HermesAgent
    from agent_infra_agent.models import AgentType, TaskDefinition, HermesAgentConfig, TodoItem, TodoStatus
    AGENT_AVAILABLE = True
except ImportError:
    AGENT_AVAILABLE = False

pytestmark = pytest.mark.skipif(not AGENT_AVAILABLE, reason="agent_infra_agent not available")


class TestHermesAgent:
    """HermesAgent 测试"""

    @pytest.fixture
    async def hermes_agent(self):
        agent = HermesAgent()
        await agent.initialize()
        yield agent
        await agent.shutdown()

    @pytest.mark.asyncio
    async def test_hermes_agent_initialization(self, hermes_agent):
        assert hermes_agent.agent_type == AgentType.HERMES
        assert hermes_agent.status.value == "idle"
        assert hermes_agent._hermes_config.evolution_enabled is True
        assert hermes_agent._hermes_config.skill_nudge_enabled is True
        assert hermes_agent._hermes_config.session_search_enabled is True

    @pytest.mark.asyncio
    async def test_hermes_agent_execute(self, hermes_agent):
        task = TaskDefinition(
            task_id="test_001",
            task_type=AgentType.HERMES,
            description="研究量子计算的发展历史",
        )
        result = await hermes_agent.execute(task)
        assert result is not None
        assert result.output is not None
        assert "研究量子计算的发展历史" in result.output.get("output", "")

    @pytest.mark.asyncio
    async def test_hermes_agent_write_todos_research(self, hermes_agent):
        todos = hermes_agent.write_todos("研究量子计算")
        assert len(todos) == 4
        assert todos[0].content == "收集相关资料：研究量子计算"
        assert todos[1].content == "分析核心问题：研究量子计算"
        assert todos[2].content == "综合研究发现：研究量子计算"
        assert todos[3].content == "撰写研究报告：研究量子计算"

    @pytest.mark.asyncio
    async def test_hermes_agent_write_todos_develop(self, hermes_agent):
        todos = hermes_agent.write_todos("开发一个Web应用")
        assert len(todos) == 5
        assert todos[0].content == "需求分析：开发一个Web应用"
        assert todos[4].content == "文档编写：开发一个Web应用"

    @pytest.mark.asyncio
    async def test_hermes_agent_write_todos_ops(self, hermes_agent):
        todos = hermes_agent.write_todos("部署应用到服务器")
        assert len(todos) == 5
        assert todos[0].content == "环境检查：部署应用到服务器"

    @pytest.mark.asyncio
    async def test_hermes_agent_write_todos_data(self, hermes_agent):
        todos = hermes_agent.write_todos("分析销售数据")
        assert len(todos) == 5
        assert todos[0].content == "数据收集：分析销售数据"
        assert todos[4].content == "报告生成：分析销售数据"

    @pytest.mark.asyncio
    async def test_hermes_agent_update_todo_status(self, hermes_agent):
        hermes_agent.write_todos("研究量子计算")
        assert len(hermes_agent._todos) > 0
        todo_id = hermes_agent._todos[0].id
        result = hermes_agent.update_todo_status(todo_id, TodoStatus.COMPLETED)
        assert result is True
        assert hermes_agent._todos[0].status == TodoStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_hermes_agent_get_todos(self, hermes_agent):
        hermes_agent.write_todos("研究量子计算")
        todos = hermes_agent.get_todos()
        assert len(todos) == 4

    @pytest.mark.asyncio
    async def test_hermes_agent_skill_nudge_integration(self, hermes_agent):
        task = TaskDefinition(
            task_id="test_002",
            task_type=AgentType.HERMES,
            description="开发Python Web服务",
        )
        result = await hermes_agent.execute(task)
        assert result is not None

    @pytest.mark.asyncio
    async def test_hermes_agent_session_recording(self, hermes_agent):
        task = TaskDefinition(
            task_id="test_003",
            task_type=AgentType.HERMES,
            description="测试会话记录功能",
        )
        await hermes_agent.execute(task)
        assert len(hermes_agent._session_records) > 0
        assert hermes_agent._session_records[0]["task_id"] == "test_003"


class TestHermesAgentConfig:
    """HermesAgentConfig 测试"""

    def test_hermes_agent_config_defaults(self):
        config = HermesAgentConfig(
            agent_id="test_hermes",
            agent_type=AgentType.HERMES,
            name="TestHermes",
        )
        assert config.evolution_enabled is True
        assert config.skill_nudge_enabled is True
        assert config.session_search_enabled is True
        assert config.auto_skill_creation is True
        assert config.min_success_for_skill == 3

    def test_hermes_agent_config_custom(self):
        config = HermesAgentConfig(
            agent_id="test_hermes",
            agent_type=AgentType.HERMES,
            name="TestHermes",
            evolution_enabled=False,
            skill_nudge_enabled=False,
        )
        assert config.evolution_enabled is False
        assert config.skill_nudge_enabled is False
