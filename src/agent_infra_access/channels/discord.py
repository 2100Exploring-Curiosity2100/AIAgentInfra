import discord
import structlog
from discord.ext import commands

from agent_infra_access.config import Settings
from agent_infra_access.converters.discord import DiscordConverter, DiscordMessage
from agent_infra_access.models import ChannelType, User
from agent_infra_access.routing.engine import RoutingEngine

logger = structlog.get_logger()


class DiscordChannelAdapter:
    def __init__(
        self,
        settings: Settings,
        routing_engine: RoutingEngine
    ):
        self.settings = settings
        self.routing_engine = routing_engine
        self.bot: commands.Bot | None = None
        self.converter = DiscordConverter()

        if settings.DISCORD_BOT_TOKEN:
            intents = discord.Intents.default()
            intents.message_content = True
            self.bot = commands.Bot(command_prefix="!", intents=intents)
            self._register_handlers()

    def _register_handlers(self) -> None:
        if self.bot is None:
            return

        bot = self.bot

        @bot.event
        async def on_ready() -> None:
            logger.info(f"Discord bot logged in as {bot.user}")

        @bot.event
        async def on_message(message: discord.Message) -> None:
            if message.author == bot.user:
                return

            if message.guild:
                if bot.user not in message.mentions:
                    return

            user_id = str(message.author.id)
            channel_id = message.channel.id
            content = message.clean_content

            logger.info(
                "Received Discord message",
                user_id=user_id,
                channel_id=channel_id
            )

            discord_message = DiscordMessage(
                content=content,
                channel_id=channel_id,
                author_id=message.author.id
            )

            user = User(id=user_id)

            try:
                response, _ = await self.routing_engine.process_channel_message(
                    channel_type=ChannelType.DISCORD,
                    channel_message=discord_message,
                    user=user,
                    channel_id=str(channel_id)
                )

                await message.channel.send(response.content)
            except Exception as e:
                logger.error(
                    "Error processing Discord message",
                    error=str(e),
                    exc_info=True
                )
                await message.channel.send("Sorry, I encountered an error processing your message.")

    async def start(self) -> None:
        if self.bot is None:
            logger.warning("Discord bot token not configured, adapter not starting")
            return

        if self.settings.DISCORD_BOT_TOKEN is None:
            logger.warning("Discord bot token not configured, adapter not starting")
            return

        logger.info("Starting Discord channel adapter")
        import asyncio
        self._bot_task = asyncio.create_task(self.bot.start(self.settings.DISCORD_BOT_TOKEN))

    async def stop(self) -> None:
        if self.bot is None:
            return

        logger.info("Stopping Discord channel adapter")
        await self.bot.close()
