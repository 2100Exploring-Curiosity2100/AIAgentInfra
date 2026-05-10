import asyncio
from uuid import uuid4

import pytest

from agent_infra_access.models import Message, User, ChannelType, MessageRole
from agent_infra_access.routing.engine import RoutingEngine
from agent_infra_access.routing.mock_downstream import MockDownstreamService
from agent_infra_access.routing.rule_based_router import RuleBasedRouter
from agent_infra_access.session.manager import SessionManager
from agent_infra_access.session.message_store import InMemoryMessageStore
from agent_infra_access.session.store import InMemorySessionStore


@pytest.mark.asyncio
async def test_access_orchestration_integration():
    """Test end-to-end integration between Access Layer and Orchestration Layer"""
    # Create dependencies
    router = RuleBasedRouter()
    downstream = MockDownstreamService()
    session_store = InMemorySessionStore()
    session_manager = SessionManager(store=session_store)
    message_store = InMemoryMessageStore()

    # Create RoutingEngine
    engine = RoutingEngine(
        router=router,
        downstream=downstream,
        session_manager=session_manager,
        message_store=message_store
    )

    # Create test user
    user = User(
        id="test_user",
        name="Test User",
        email="test@example.com"
    )

    # Test message processing
    test_message = "Hello, can you help me?"
    channel_type = ChannelType.WEB_PORTAL
    
    # Use WebPortalMessage for testing
    from agent_infra_access.converters.web_portal import WebPortalMessage
    channel_message = WebPortalMessage(content=test_message)

    # Process the message
    response, session = await engine.process_channel_message(
        channel_type=channel_type,
        channel_message=channel_message,
        user=user
    )

    # Verify response
    assert response is not None
    from agent_infra_access.converters.web_portal import WebPortalMessage
    assert isinstance(response, WebPortalMessage)
    assert "Orchestration Layer" in response.content

    # Verify session was created
    assert session is not None
    assert session.id is not None

    # Verify messages were stored
    messages = await message_store.get_by_session(session.id)
    assert len(messages) == 2  # One user message, one assistant response
    assert messages[0].role == MessageRole.USER
    assert messages[0].content == test_message
    assert messages[1].role == MessageRole.ASSISTANT
    assert "Orchestration Layer" in messages[1].content


@pytest.mark.asyncio
async def test_orchestration_service_directly():
    """Test the OrchestrationService directly"""
    from agent_infra_orchestration.access_integration import OrchestrationService

    # Create OrchestrationService
    service = OrchestrationService()

    # Create test message
    test_session_id = uuid4()
    test_message = Message(
        session_id=test_session_id,
        role=MessageRole.USER,
        content="Test message for orchestration",
        metadata={"test_key": "test_value"}
    )

    # Process the message
    response = await service.process_message(
        message=test_message,
        agent_id="test_agent",
        metadata={"test_metadata": "test_value"}
    )

    # Verify response
    assert response is not None
    assert isinstance(response, Message)
    assert response.session_id == test_session_id
    assert response.role == MessageRole.ASSISTANT
    assert "Orchestration Layer" in response.content
    assert response.metadata["agent_id"] == "test_agent"
    assert response.metadata["test_metadata"] == "test_value"
