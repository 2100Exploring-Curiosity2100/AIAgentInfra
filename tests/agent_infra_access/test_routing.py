import pytest
from uuid import uuid4

from src.agent_infra_access.models import Message, User, ChannelType, MessageRole
from src.agent_infra_access.routing.router import BaseRouter, RoutingDecision
from src.agent_infra_access.routing.rule_based_router import (
    RuleBasedRouter,
    RoutingRule,
    RuleType,
)
from src.agent_infra_access.routing.engine import RoutingEngine, DownstreamService
from src.agent_infra_access.routing.mock_downstream import MockDownstreamService
from src.agent_infra_access.session.manager import SessionManager
from src.agent_infra_access.session.store import InMemorySessionStore
from src.agent_infra_access.session.message_store import InMemoryMessageStore


class TestRuleBasedRouter:
    @pytest.mark.asyncio
    async def test_default_routing(self):
        router = RuleBasedRouter(default_agent_id="default_agent")
        user = User(id="test_user")
        message = Message(
            session_id=uuid4(),
            role=MessageRole.USER,
            content="Hello"
        )

        decision = await router.route(message, user, ChannelType.WEB_PORTAL)
        assert decision.agent_id == "default_agent"

    @pytest.mark.asyncio
    async def test_channel_routing(self):
        router = RuleBasedRouter()
        router.add_rule(
            RoutingRule(
                rule_type=RuleType.CHANNEL,
                condition="slack",
                agent_id="slack_agent",
                priority=10
            )
        )
        user = User(id="test_user")
        message = Message(
            session_id=uuid4(),
            role=MessageRole.USER,
            content="Hello"
        )

        decision = await router.route(message, user, ChannelType.SLACK)
        assert decision.agent_id == "slack_agent"

    @pytest.mark.asyncio
    async def test_content_routing(self):
        router = RuleBasedRouter()
        router.add_rule(
            RoutingRule(
                rule_type=RuleType.CONTENT,
                condition="help",
                agent_id="help_agent",
                priority=5
            )
        )
        user = User(id="test_user")
        message = Message(
            session_id=uuid4(),
            role=MessageRole.USER,
            content="I need help!"
        )

        decision = await router.route(message, user, ChannelType.WEB_PORTAL)
        assert decision.agent_id == "help_agent"


class TestRoutingEngine:
    @pytest.fixture
    def session_manager(self):
        return SessionManager(InMemorySessionStore())

    @pytest.fixture
    def message_store(self):
        return InMemoryMessageStore()

    @pytest.fixture
    def router(self):
        router = RuleBasedRouter()
        router.add_rule(
            RoutingRule(RuleType.CHANNEL, "slack", "slack_agent", priority=10)
        )
        router.add_rule(
            RoutingRule(RuleType.CONTENT, "help", "help_agent", priority=5)
        )
        return router

    @pytest.fixture
    def downstream(self):
        return MockDownstreamService()

    @pytest.mark.asyncio
    async def test_routing_engine_process_message(
        self,
        session_manager,
        router,
        downstream,
        message_store
    ):
        engine = RoutingEngine(router, downstream, session_manager, message_store)
        user = User(id="test_user")

        from src.agent_infra_access.converters.web_portal import WebPortalMessage
        channel_message = WebPortalMessage(content="Hello!")

        response, session = await engine.process_channel_message(
            channel_type=ChannelType.WEB_PORTAL,
            channel_message=channel_message,
            user=user
        )

        assert "Hello from the Orchestration Layer!" in response.content
        assert session is not None
