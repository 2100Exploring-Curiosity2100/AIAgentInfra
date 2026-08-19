from typing import Any
from uuid import UUID

from pydantic import BaseModel

from ..models import ChannelType, Message, MessageRole, User
from .base import BaseConverter


class DiscordMessage(BaseModel):
    content: str
    channel_id: int
    author_id: int
    metadata: dict[str, Any] = {}


class DiscordConverter(BaseConverter):
    channel_type = ChannelType.DISCORD

    def to_internal(
        self,
        channel_message: DiscordMessage,
        user: User,
        session_id: UUID
    ) -> Message:
        return Message(
            session_id=session_id,
            role=MessageRole.USER,
            content=channel_message.content,
            channel_metadata={
                "channel_id": channel_message.channel_id,
                "author_id": channel_message.author_id,
                **channel_message.metadata
            }
        )

    def from_internal(
        self,
        message: Message
    ) -> DiscordMessage:
        return DiscordMessage(
            content=message.content,
            channel_id=message.channel_metadata.get("channel_id", 0),
            author_id=0,
            metadata=message.metadata
        )
