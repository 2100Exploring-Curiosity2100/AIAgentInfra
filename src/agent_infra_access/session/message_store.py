from abc import ABC, abstractmethod
from typing import List
from uuid import UUID

from ..models import Message


class MessageStore(ABC):
    @abstractmethod
    async def add(self, message: Message) -> None:
        pass

    @abstractmethod
    async def get_by_session(self, session_id: UUID) -> List[Message]:
        pass


class InMemoryMessageStore(MessageStore):
    def __init__(self) -> None:
        self._messages: dict[UUID, List[Message]] = {}

    async def add(self, message: Message) -> None:
        if message.session_id not in self._messages:
            self._messages[message.session_id] = []
        self._messages[message.session_id].append(message)

    async def get_by_session(self, session_id: UUID) -> List[Message]:
        return self._messages.get(session_id, [])
