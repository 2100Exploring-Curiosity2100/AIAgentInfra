import pytest
from uuid import UUID, uuid4
from datetime import datetime, timedelta

from agent_infra_access.models import Session, User, ChannelType
from agent_infra_access.session.store import (
    SessionStore,
    InMemorySessionStore,
    RedisSessionStore,
)
from agent_infra_access.session.manager import SessionManager


@pytest.fixture
def test_user():
    return User(id="test-user-1", name="Test User", email="test@example.com")


@pytest.fixture
def in_memory_store():
    return InMemorySessionStore()


@pytest.fixture
def session_manager(in_memory_store):
    return SessionManager(in_memory_store)


class TestInMemorySessionStore:
    @pytest.mark.asyncio
    async def test_set_and_get(self, in_memory_store, test_user):
        session = Session(
            id=uuid4(),
            user=test_user,
            channel_type=ChannelType.WEB_PORTAL,
            channel_id="channel-123",
        )
        await in_memory_store.set(session)
        retrieved = await in_memory_store.get(session.id)
        assert retrieved is not None
        assert retrieved.id == session.id
        assert retrieved.user.id == test_user.id

    @pytest.mark.asyncio
    async def test_get_nonexistent(self, in_memory_store):
        retrieved = await in_memory_store.get(uuid4())
        assert retrieved is None

    @pytest.mark.asyncio
    async def test_delete(self, in_memory_store, test_user):
        session = Session(
            id=uuid4(),
            user=test_user,
            channel_type=ChannelType.WEB_PORTAL,
        )
        await in_memory_store.set(session)
        assert await in_memory_store.exists(session.id)
        await in_memory_store.delete(session.id)
        assert not await in_memory_store.exists(session.id)
        assert await in_memory_store.get(session.id) is None

    @pytest.mark.asyncio
    async def test_exists(self, in_memory_store, test_user):
        session_id = uuid4()
        assert not await in_memory_store.exists(session_id)
        session = Session(
            id=session_id,
            user=test_user,
            channel_type=ChannelType.WEB_PORTAL,
        )
        await in_memory_store.set(session)
        assert await in_memory_store.exists(session_id)

    @pytest.mark.asyncio
    async def test_updated_at_updates(self, in_memory_store, test_user):
        session = Session(
            id=uuid4(),
            user=test_user,
            channel_type=ChannelType.WEB_PORTAL,
        )
        original_updated_at = session.updated_at
        await in_memory_store.set(session)
        retrieved = await in_memory_store.get(session.id)
        assert retrieved.updated_at >= original_updated_at


class TestSessionManager:
    @pytest.mark.asyncio
    async def test_create_session(self, session_manager, test_user):
        session = await session_manager.create_session(
            user=test_user,
            channel_type=ChannelType.SLACK,
            channel_id="slack-123",
            metadata={"key": "value"},
        )
        assert session.id is not None
        assert session.user.id == test_user.id
        assert session.channel_type == ChannelType.SLACK
        assert session.channel_id == "slack-123"
        assert session.metadata == {"key": "value"}

    @pytest.mark.asyncio
    async def test_get_session(self, session_manager, test_user):
        created = await session_manager.create_session(
            user=test_user,
            channel_type=ChannelType.REST_API,
        )
        retrieved = await session_manager.get_session(created.id)
        assert retrieved is not None
        assert retrieved.id == created.id

    @pytest.mark.asyncio
    async def test_update_session(self, session_manager, test_user):
        session = await session_manager.create_session(
            user=test_user,
            channel_type=ChannelType.CLI,
        )
        session.metadata["new_key"] = "new_value"
        await session_manager.update_session(session)
        updated = await session_manager.get_session(session.id)
        assert updated.metadata["new_key"] == "new_value"

    @pytest.mark.asyncio
    async def test_delete_session(self, session_manager, test_user):
        session = await session_manager.create_session(
            user=test_user,
            channel_type=ChannelType.DISCORD,
        )
        assert await session_manager.get_session(session.id) is not None
        await session_manager.delete_session(session.id)
        assert await session_manager.get_session(session.id) is None

    @pytest.mark.asyncio
    async def test_continue_session(self, session_manager, test_user):
        original = await session_manager.create_session(
            user=test_user,
            channel_type=ChannelType.WEB_PORTAL,
            channel_id="web-456",
        )
        continued = await session_manager.continue_session(
            original.id,
            new_channel_type=ChannelType.SLACK,
            new_channel_id="slack-789",
        )
        assert continued is not None
        assert continued.id == original.id
        assert continued.channel_type == ChannelType.SLACK
        assert continued.channel_id == "slack-789"
        assert continued.user.id == test_user.id

    @pytest.mark.asyncio
    async def test_continue_nonexistent_session(self, session_manager):
        result = await session_manager.continue_session(
            uuid4(),
            new_channel_type=ChannelType.WEB_PORTAL,
        )
        assert result is None
