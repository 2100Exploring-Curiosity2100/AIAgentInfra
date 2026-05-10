import pytest
from unittest.mock import AsyncMock, MagicMock, patch

try:
    from agent_infra_agent.sub_agents.research import ResearchAgent
    from agent_infra_agent.sub_agents.code_agent import CodeAgent
    from agent_infra_agent.sub_agents.ops import OpsAgent
    from agent_infra_agent.sub_agents.data import DataAgent
    from agent_infra_agent.models import AgentType, TaskDefinition
    from agent_infra_agent.evolution.engine import EvolutionEngine
    SUB_AGENTS_AVAILABLE = True
except ImportError:
    SUB_AGENTS_AVAILABLE = False

pytestmark = pytest.mark.skipif(not SUB_AGENTS_AVAILABLE, reason="agent_infra_agent not available")


class TestResearchAgentEvolution:
    """ResearchAgent 进化引擎集成测试"""

    @pytest.fixture
    async def research_agent(self):
        agent = ResearchAgent()
        await agent.initialize()
        yield agent
        await agent.shutdown()

    @pytest.mark.asyncio
    async def test_research_agent_write_todos(self, research_agent):
        todos = research_agent.write_todos("研究量子计算")
        assert len(todos) == 4
        assert "收集资料" in todos[0].content

    @pytest.mark.asyncio
    async def test_research_agent_execute_with_evolution(self, research_agent):
        task = TaskDefinition(
            task_id="research_001",
            task_type=AgentType.RESEARCH,
            description="研究人工智能的发展",
        )
        result = await research_agent.execute(task)
        assert result is not None

    @pytest.mark.asyncio
    async def test_research_agent_delegate_task(self, research_agent):
        result = await research_agent.delegate_task(
            AgentType.CODE,
            "编写一个排序算法",
        )
        assert result is not None


class TestCodeAgentEvolution:
    """CodeAgent 进化引擎集成测试"""

    @pytest.fixture
    async def code_agent(self):
        agent = CodeAgent()
        await agent.initialize()
        yield agent
        await agent.shutdown()

    @pytest.mark.asyncio
    async def test_code_agent_write_todos(self, code_agent):
        todos = code_agent.write_todos("开发Web应用")
        assert len(todos) == 5
        assert "需求分析" in todos[0].content

    @pytest.mark.asyncio
    async def test_code_agent_execute_with_evolution(self, code_agent):
        task = TaskDefinition(
            task_id="code_001",
            task_type=AgentType.CODE,
            description="编写一个排序算法",
        )
        result = await code_agent.execute(task)
        assert result is not None

    @pytest.mark.asyncio
    async def test_code_agent_delegate_task(self, code_agent):
        result = await code_agent.delegate_task(
            AgentType.RESEARCH,
            "研究量子计算",
        )
        assert result is not None


class TestOpsAgentEvolution:
    """OpsAgent 进化引擎集成测试"""

    @pytest.fixture
    async def ops_agent(self):
        agent = OpsAgent()
        await agent.initialize()
        yield agent
        await agent.shutdown()

    @pytest.mark.asyncio
    async def test_ops_agent_write_todos(self, ops_agent):
        todos = ops_agent.write_todos("部署应用到K8s")
        assert len(todos) == 5
        assert "环境检查" in todos[0].content

    @pytest.mark.asyncio
    async def test_ops_agent_execute_with_evolution(self, ops_agent):
        task = TaskDefinition(
            task_id="ops_001",
            task_type=AgentType.OPS,
            description="排查服务响应慢的问题",
        )
        result = await ops_agent.execute(task)
        assert result is not None

    @pytest.mark.asyncio
    async def test_ops_agent_delegate_task(self, ops_agent):
        result = await ops_agent.delegate_task(
            AgentType.DATA,
            "分析性能数据",
        )
        assert result is not None


class TestDataAgentEvolution:
    """DataAgent 进化引擎集成测试"""

    @pytest.fixture
    async def data_agent(self):
        agent = DataAgent()
        await agent.initialize()
        yield agent
        await agent.shutdown()

    @pytest.mark.asyncio
    async def test_data_agent_write_todos(self, data_agent):
        todos = data_agent.write_todos("分析用户行为数据")
        assert len(todos) == 5
        assert "数据收集" in todos[0].content

    @pytest.mark.asyncio
    async def test_data_agent_execute_with_evolution(self, data_agent):
        task = TaskDefinition(
            task_id="data_001",
            task_type=AgentType.DATA,
            description="生成销售报表",
        )
        result = await data_agent.execute(task)
        assert result is not None

    @pytest.mark.asyncio
    async def test_data_agent_delegate_task(self, data_agent):
        result = await data_agent.delegate_task(
            AgentType.CODE,
            "开发数据可视化图表",
        )
        assert result is not None
