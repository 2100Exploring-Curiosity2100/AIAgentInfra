from typing import Dict, Type

from .base import BaseConverter
from .web_portal import WebPortalConverter
from .rest_api import RestAPIConverter
from .slack import SlackConverter
from .discord import DiscordConverter
from .cli import CLIConverter
from ..models import ChannelType


_converters: Dict[ChannelType, Type[BaseConverter]] = {
    ChannelType.WEB_PORTAL: WebPortalConverter,
    ChannelType.REST_API: RestAPIConverter,
    ChannelType.SLACK: SlackConverter,
    ChannelType.DISCORD: DiscordConverter,
    ChannelType.CLI: CLIConverter,
}


def get_converter(channel_type: ChannelType) -> BaseConverter:
    converter_cls = _converters.get(channel_type)
    if not converter_cls:
        raise ValueError(f"No converter found for channel type: {channel_type}")
    return converter_cls()
