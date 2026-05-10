from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from ..models import Session


class SessionStore(ABC):
    @abstractmethod
    async def get(self, session_id: UUID) -> Session | None:
        pass

    @abstractmethod
    async def set(self, session: Session) -> None:
        pass

    @abstractmethod
    async def delete(self, session_id: UUID) -> None:
        pass

    @abstractmethod
    async def exists(self, session_id: UUID) -> bool:
        pass


class InMemorySessionStore(SessionStore):
    def __init__(self) -> None:
        self._sessions: dict[UUID, Session] = {}

    async def get(self, session_id: UUID) -> Session | None:
        return self._sessions.get(session_id)

    async def set(self, session: Session) -> None:
        session.updated_at = datetime.now(timezone.utc)
        self._sessions[session.id] = session

    async def delete(self, session_id: UUID) -> None:
        if session_id in self._sessions:
            del self._sessions[session_id]

    async def exists(self, session_id: UUID) -> bool:
        return session_id in self._sessions


class RedisSessionStore(SessionStore):
    def __init__(self, redis_client: Any, ttl: int | None = None) -> None:
        self._redis = redis_client
        self._ttl = ttl

    async def get(self, session_id: UUID) -> Session | None:
        data = await self._redis.get(str(session_id))
        if not data:
            return None
        return Session.model_validate_json(data)

    async def set(self, session: Session) -> None:
        session.updated_at = datetime.now(timezone.utc)
        data = session.model_dump_json()
        if self._ttl:
            await self._redis.setex(str(session.id), self._ttl, data)
        else:
            await self._redis.set(str(session.id), data)

    async def delete(self, session_id: UUID) -> None:
        await self._redis.delete(str(session_id))

    async def exists(self, session_id: UUID) -> bool:
        count = await self._redis.exists(str(session_id))
        return bool(count > 0)
