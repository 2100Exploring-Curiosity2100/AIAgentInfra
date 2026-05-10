from typing import Any

import structlog
from slack_bolt.async_app import AsyncApp
from slack_sdk.web.async_client import AsyncWebClient

from agent_infra_access.config import Settings
from agent_infra_access.converters.slack import SlackConverter, SlackMessage
from agent_infra_access.models import ChannelType, User
from agent_infra_access.routing.engine import RoutingEngine

logger = structlog.get_logger()


class SlackChannelAdapter:
    def __init__(
        self,
        settings: Settings,
        routing_engine: RoutingEngine
    ):
        self.settings = settings
        self.routing_engine = routing_engine
        self.app: AsyncApp | None = None
        self.converter = SlackConverter()

        if settings.SLACK_BOT_TOKEN:
            self.app = AsyncApp(token=settings.SLACK_BOT_TOKEN)
            self._register_handlers()

    def _register_handlers(self) -> None:
        if self.app is None:
            return

        @self.app.event("message")
        async def handle_message(event: dict[str, Any], client: AsyncWebClient) -> None:
            if event.get("subtype") in ["bot_message", "message_changed", "message_deleted"]:
                return

            user_id = event.get("user", "")
            channel_id = event.get("channel", "")
            text = event.get("text", "")
            ts = event.get("ts", "")

            logger.info(
                "Received Slack message",
                user_id=user_id,
                channel_id=channel_id,
                ts=ts
            )

            slack_message = SlackMessage(
                text=text,
                channel=channel_id,
                user=user_id,
                ts=ts
            )

            user = User(id=user_id)

            try:
                response, _ = await self.routing_engine.process_channel_message(
                    channel_type=ChannelType.SLACK,
                    channel_message=slack_message,
                    user=user,
                    channel_id=channel_id
                )

                await client.chat_postMessage(
                    channel=channel_id,
                    text=response.content
                )
            except Exception as e:
                logger.error(
                    "Error processing Slack message",
                    error=str(e),
                    exc_info=True
                )
                await client.chat_postMessage(
                    channel=channel_id,
                    text="Sorry, I encountered an error processing your message."
                )

        @self.app.event("app_mention")
        async def handle_app_mention(event: dict[str, Any], client: AsyncWebClient) -> None:
            user_id = event.get("user", "")
            channel_id = event.get("channel", "")
            text = event.get("text", "")
            ts = event.get("ts", "")

            logger.info(
                "Received Slack app mention",
                user_id=user_id,
                channel_id=channel_id,
                ts=ts
            )

            slack_message = SlackMessage(
                text=text,
                channel=channel_id,
                user=user_id,
                ts=ts
            )

            user = User(id=user_id)

            try:
                response, _ = await self.routing_engine.process_channel_message(
                    channel_type=ChannelType.SLACK,
                    channel_message=slack_message,
                    user=user,
                    channel_id=channel_id
                )

                await client.chat_postMessage(
                    channel=channel_id,
                    text=response.text
                )
            except Exception as e:
                logger.error(
                    "Error processing Slack app mention",
                    error=str(e),
                    exc_info=True
                )
                await client.chat_postMessage(
                    channel=channel_id,
                    text="Sorry, I encountered an error processing your message."
                )

    async def start(self) -> None:
        if self.app is None:
            logger.warning("Slack bot token not configured, adapter not starting")
            return

        logger.info("Slack channel adapter initialized (web server would start here in production)")

    async def stop(self) -> None:
        if self.app is None:
            return

        logger.info("Slack channel adapter stopping (web server would stop here in production)")
