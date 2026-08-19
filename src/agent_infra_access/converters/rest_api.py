from typing import Any
from uuid import UUID

from pydantic import BaseModel

from ..models import ChannelType, Message, MessageRole, User
from .base import BaseConverter


class RestAPIMessage(BaseModel):
    content: str
    metadata: dict[str, Any] = {}


class RestAPIConverter(BaseConverter):
    channel_type = ChannelType.REST_API

    def to_internal(
        self,
        channel_message: RestAPIMessage,
        user: User,
        session_id: UUID
    ) -> Message:
        return Message(
            session_id=session_id,
            role=MessageRole.USER,
            content=channel_message.content,
            channel_metadata=channel_message.metadata
        )

    def from_internal(
        self,
        message: Message
    ) -> RestAPIMessage:
        return RestAPIMessage(
            content=message.content,
            metadata=message.metadata
        )
