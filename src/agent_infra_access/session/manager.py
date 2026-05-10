from uuid import UUID

from ..models import ChannelType, Session, User
from .store import SessionStore


class SessionManager:
    def __init__(self, store: SessionStore):
        self._store = store

    async def create_session(
        self,
        user: User,
        channel_type: ChannelType,
        channel_id: str | None = None,
        metadata: dict | None = None,
    ) -> Session:
        session = Session(
            user=user,
            channel_type=channel_type,
            channel_id=channel_id,
            metadata=metadata or {},
        )
        await self._store.set(session)
        return session

    async def get_session(self, session_id: UUID) -> Session | None:
        return await self._store.get(session_id)

    async def update_session(self, session: Session) -> None:
        await self._store.set(session)

    async def delete_session(self, session_id: UUID) -> None:
        await self._store.delete(session_id)

    async def continue_session(
        self,
        session_id: UUID,
        new_channel_type: ChannelType,
        new_channel_id: str | None = None,
    ) -> Session | None:
        session = await self._store.get(session_id)
        if not session:
            return None
        session.channel_type = new_channel_type
        if new_channel_id is not None:
            session.channel_id = new_channel_id
        await self._store.set(session)
        return session
