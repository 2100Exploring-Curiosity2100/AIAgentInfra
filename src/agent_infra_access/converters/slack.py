from typing import Any
from uuid import UUID

from pydantic import BaseModel

from ..models import ChannelType, Message, MessageRole, User
from .base import BaseConverter


class SlackMessage(BaseModel):
    text: str
    channel: str
    user: str
    ts: str
    metadata: dict[str, Any] = {}


class SlackConverter(BaseConverter):
    channel_type = ChannelType.SLACK

    def to_internal(
        self,
        channel_message: SlackMessage,
        user: User,
        session_id: UUID
    ) -> Message:
        return Message(
            session_id=session_id,
            role=MessageRole.USER,
            content=channel_message.text,
            channel_metadata={
                "channel": channel_message.channel,
                "ts": channel_message.ts,
                **channel_message.metadata
            }
        )

    def from_internal(
        self,
        message: Message
    ) -> SlackMessage:
        return SlackMessage(
            text=message.content,
            channel=message.channel_metadata.get("channel", ""),
            user="",
            ts="",
            metadata=message.metadata
        )
