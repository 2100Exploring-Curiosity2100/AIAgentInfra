import pytest
from uuid import uuid4

from src.agent_infra_access.converters.discord import DiscordMessage, DiscordConverter
from src.agent_infra_access.models import User, MessageRole, ChannelType, Message


class TestDiscordConverter:
    def test_to_internal(self):
        converter = DiscordConverter()
        session_id = uuid4()
        user = User(id="1234567890")

        discord_msg = DiscordMessage(
            content="Hello, Discord!",
            channel_id=9876543210,
            author_id=1234567890
        )

        internal_msg = converter.to_internal(discord_msg, user, session_id)

        assert internal_msg.session_id == session_id
        assert internal_msg.role == MessageRole.USER
        assert internal_msg.content == "Hello, Discord!"
        assert internal_msg.channel_metadata["channel_id"] == 9876543210
        assert internal_msg.channel_metadata["author_id"] == 1234567890

    def test_from_internal(self):
        converter = DiscordConverter()
        session_id = uuid4()

        internal_msg = Message(
            session_id=session_id,
            role=MessageRole.ASSISTANT,
            content="Hello back!",
            channel_metadata={"channel_id": 9876543210}
        )

        from_converter = converter.from_internal(internal_msg)

        assert from_converter.content == "Hello back!"
        assert from_converter.channel_id == 9876543210
