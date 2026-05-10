import pytest
from uuid import uuid4

from src.agent_infra_access.converters.slack import SlackMessage, SlackConverter
from src.agent_infra_access.models import User, MessageRole, ChannelType, Message


class TestSlackConverter:
    def test_to_internal(self):
        converter = SlackConverter()
        session_id = uuid4()
        user = User(id="U12345")

        slack_msg = SlackMessage(
            text="Hello, world!",
            channel="C67890",
            user="U12345",
            ts="1234567890.123456"
        )

        internal_msg = converter.to_internal(slack_msg, user, session_id)

        assert internal_msg.session_id == session_id
        assert internal_msg.role == MessageRole.USER
        assert internal_msg.content == "Hello, world!"
        assert internal_msg.channel_metadata["channel"] == "C67890"
        assert internal_msg.channel_metadata["ts"] == "1234567890.123456"

    def test_from_internal(self):
        converter = SlackConverter()
        session_id = uuid4()

        internal_msg = Message(
            session_id=session_id,
            role=MessageRole.ASSISTANT,
            content="Hello back!",
            channel_metadata={"channel": "C67890"}
        )

        from_converter = converter.from_internal(internal_msg)

        assert from_converter.text == "Hello back!"
        assert from_converter.channel == "C67890"
