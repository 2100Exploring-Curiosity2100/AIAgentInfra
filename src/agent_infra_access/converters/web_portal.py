from uuid import UUID
from typing import Any

from pydantic import BaseModel

from .base import BaseConverter
from ..models import Message, User, ChannelType, MessageRole


class WebPortalMessage(BaseModel):
    content: str
    metadata: dict[str, Any] = {}


class WebPortalConverter(BaseConverter):
    channel_type = ChannelType.WEB_PORTAL

    def to_internal(
        self,
        channel_message: WebPortalMessage,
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
    ) -> WebPortalMessage:
        return WebPortalMessage(
            content=message.content,
            metadata=message.metadata
        )
