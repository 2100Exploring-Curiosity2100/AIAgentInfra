from typing import Any
from uuid import UUID

from pydantic import BaseModel

from ..models import ChannelType, Message, MessageRole, User
from .base import BaseConverter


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
