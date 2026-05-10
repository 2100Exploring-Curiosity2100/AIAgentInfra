import pytest
from uuid import uuid4

from src.agent_infra_access.models import User, ChannelType
from src.agent_infra_access.converters.registry import get_converter
from src.agent_infra_access.converters.web_portal import WebPortalMessage, WebPortalConverter
from src.agent_infra_access.converters.rest_api import RestAPIMessage, RestAPIConverter
from src.agent_infra_access.converters.slack import SlackMessage, SlackConverter
from src.agent_infra_access.converters.discord import DiscordMessage, DiscordConverter
from src.agent_infra_access.converters.cli import CLIMessage, CLIConverter


class TestConverters:
    def test_get_converter(self):
        assert isinstance(get_converter(ChannelType.WEB_PORTAL), WebPortalConverter)
        assert isinstance(get_converter(ChannelType.REST_API), RestAPIConverter)
        assert isinstance(get_converter(ChannelType.SLACK), SlackConverter)
        assert isinstance(get_converter(ChannelType.DISCORD), DiscordConverter)
        assert isinstance(get_converter(ChannelType.CLI), CLIConverter)

    def test_web_portal_converter(self):
        converter = WebPortalConverter()
        user = User(id="test_user")
        session_id = uuid4()
        channel_msg = WebPortalMessage(content="Hello web portal!")

        internal_msg = converter.to_internal(channel_msg, user, session_id)
        assert internal_msg.content == "Hello web portal!"
        assert internal_msg.session_id == session_id

        converted_back = converter.from_internal(internal_msg)
        assert converted_back.content == "Hello web portal!"

    def test_slack_converter(self):
        converter = SlackConverter()
        user = User(id="test_user")
        session_id = uuid4()
        channel_msg = SlackMessage(
            text="Hello Slack!",
            channel="C12345",
            user="U12345",
            ts="12345"
        )

        internal_msg = converter.to_internal(channel_msg, user, session_id)
        assert internal_msg.content == "Hello Slack!"
        assert internal_msg.channel_metadata["channel"] == "C12345"

        converted_back = converter.from_internal(internal_msg)
        assert converted_back.text == "Hello Slack!"
        assert converted_back.channel == "C12345"
