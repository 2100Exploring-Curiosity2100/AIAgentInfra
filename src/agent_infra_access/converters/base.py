from abc import ABC, abstractmethod
from typing import Any

from ..models import ChannelType, Message, User


class BaseConverter(ABC):
    channel_type: ChannelType

    @abstractmethod
    def to_internal(
        self,
        channel_message: Any,
        user: User,
        session_id: Any
    ) -> Message:
        pass

    @abstractmethod
    def from_internal(
        self,
        message: Message
    ) -> Any:
        pass
