import pytest
from unittest.mock import AsyncMock

try:
    from agent_infra_agent.evolution.engine import EvolutionEngine
    from agent_infra_agent.evolution.session_searcher import SessionSearcher
    from agent_infra_agent.evolution.skill_refiner import SkillRefiner
    from agent_infra_agent.evolution.user_modeler import UserModeler
    from agent_infra_agent.evolution.user_profile_store import UserProfileStore
    EVOLUTION_AVAILABLE = True
except ImportError:
    EVOLUTION_AVAILABLE = False

pytestmark = pytest.mark.skipif(not EVOLUTION_AVAILABLE, reason="agent_infra_agent not available")


class TestSessionSearcher:
    """会话搜索器测试"""

    @pytest.fixture
    def session_searcher(self):
        return SessionSearcher(max_records=100)

    @pytest.mark.asyncio
    async def test_record_session(self, session_searcher):
        await session_searcher.record_session(
            session_id="session_001",
            agent_id="hermes_001",
            messages_summary="完成了Python开发任务",
        )
        assert len(session_searcher._records) == 1

    @pytest.mark.asyncio
    async def test_search_sessions(self, session_searcher):
        await session_searcher.record_session(
            session_id="session_001",
            agent_id="hermes_001",
            messages_summary="完成了Python开发任务",
        )
        await session_searcher.record_session(
            session_id="session_002",
            agent_id="hermes_001",
            messages_summary="进行了数据分析",
        )
        results = await session_searcher.search("Python")
        assert len(results) >= 1

    @pytest.mark.asyncio
    async def test_search_sessions_by_agent(self, session_searcher):
        await session_searcher.record_session(
            session_id="session_001",
            agent_id="hermes_001",
            messages_summary="任务一",
        )
        await session_searcher.record_session(
            session_id="session_002",
            agent_id="hermes_002",
            messages_summary="任务二",
        )
        results = await session_searcher.search("任务", agent_id="hermes_001")
        assert len(results) == 1
        assert results[0]["agent_id"] == "hermes_001"

    @pytest.mark.asyncio
    async def test_get_recent_sessions(self, session_searcher):
        for i in range(5):
            await session_searcher.record_session(
                session_id=f"session_{i}",
                agent_id="hermes_001",
                messages_summary=f"会话{i}",
            )
        recent = await session_searcher.get_recent(limit=3)
        assert len(recent) == 3

    def test_session_searcher_stats(self, session_searcher):
        stats = session_searcher.get_stats()
        assert "total_records" in stats
        assert "max_records" in stats


class TestEvolutionEngineSkillNudge:
    """进化引擎技能提醒测试"""

    @pytest.fixture
    def engine(self):
        return EvolutionEngine()

    @pytest.mark.asyncio
    async def test_get_relevant_skills_empty(self, engine):
        skills = await engine.get_relevant_skills("Python Web开发")
        assert isinstance(skills, list)

    @pytest.mark.asyncio
    async def test_get_relevant_skills_with_skills(self, engine):
        skill_refiner = engine._skill_refiner
        skill_refiner._skills["python_web_skill"] = {
            "name": "Python Web开发",
            "description": "使用Python进行Web服务开发",
            "tags": ["python", "web", "开发"],
        }
        skills = await engine.get_relevant_skills("Python Web开发")
        assert len(skills) > 0
        assert skills[0]["name"] == "Python Web开发"


class TestEvolutionEngineSessionSearch:
    """进化引擎会话搜索测试"""

    @pytest.fixture
    def engine(self):
        return EvolutionEngine()

    @pytest.mark.asyncio
    async def test_search_sessions(self, engine):
        results = await engine.search_sessions("测试查询")
        assert isinstance(results, list)

    @pytest.mark.asyncio
    async def test_on_task_complete_records_session(self, engine):
        await engine.on_task_complete(
            agent_id="test_agent",
            task={"task_id": "t1", "description": "测试任务", "type": "general"},
            result={"status": "completed"},
        )
        stats = await engine.get_evolution_stats()
        assert "session_searcher" in stats


class TestHonchoUserModeling:
    """Honcho 风格用户建模测试"""

    @pytest.fixture
    def user_modeler(self):
        profile_store = UserProfileStore()
        return UserModeler(profile_store=profile_store)

    @pytest.mark.asyncio
    async def test_build_deep_profile(self, user_modeler):
        interactions = [
            {"content": "开发一个Python Web应用", "task_type": "code"},
            {"content": "用Python写数据分析脚本", "task_type": "data"},
            {"content": "Python自动化运维任务", "task_type": "ops"},
        ]
        profile = await user_modeler.build_deep_profile("user_001", interactions)
        assert "domains" in profile
        assert "interaction_style" in profile
        assert profile["total_interactions"] == 3

    @pytest.mark.asyncio
    async def test_personalized_recommendations(self, user_modeler):
        interactions = [
            {"content": "开发Python应用", "task_type": "code"},
            {"content": "Python编程", "task_type": "code"},
            {"content": "写Python代码", "task_type": "code"},
        ]
        await user_modeler.build_deep_profile("user_002", interactions)
        recs = await user_modeler.get_personalized_recommendations("user_002")
        assert "preferred_agent_types" in recs
        assert "suggested_tools" in recs
