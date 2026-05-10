from datetime import datetime
from uuid import UUID, uuid4

from agent_infra_access.models import (
    ChannelType,
    Message,
    MessageRole,
    Session,
    User,
)


def test_user_creation():
    user = User(id="user-123", name="Test User", email="test@example.com")
    assert user.id == "user-123"
    assert user.name == "Test User"
    assert user.email == "test@example.com"
    assert user.metadata == {}


def test_session_creation():
    user = User(id="user-123")
    session = Session(user=user, channel_type=ChannelType.REST_API)
    assert isinstance(session.id, UUID)
    assert session.user == user
    assert session.channel_type == ChannelType.REST_API
    assert isinstance(session.created_at, datetime)
    assert isinstance(session.updated_at, datetime)
    assert session.metadata == {}


def test_message_creation():
    session_id = uuid4()
    message = Message(
        session_id=session_id,
        role=MessageRole.USER,
        content="Hello, world!",
    )
    assert isinstance(message.id, UUID)
    assert message.session_id == session_id
    assert message.role == MessageRole.USER
    assert message.content == "Hello, world!"
    assert isinstance(message.timestamp, datetime)
    assert message.channel_metadata == {}
    assert message.metadata == {}
