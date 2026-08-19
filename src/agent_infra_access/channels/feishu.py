"""飞书渠道适配器"""
from typing import Any

import structlog

from agent_infra_access.models import ChannelType
from agent_infra_access.routing.engine import RoutingEngine

logger = structlog.get_logger(__name__)


class FeishuChannelAdapter:
    """飞书渠道适配器

    处理飞书机器人的消息接收和回复
    """

    def __init__(self, settings: Any, routing_engine: RoutingEngine):
        self._settings = settings
        self._routing_engine = routing_engine
        self._logger = logger.bind(component="FeishuChannelAdapter")

    async def start(self) -> None:
        """启动飞书适配器"""
        self._logger.info("飞书适配器已启动")

    async def stop(self) -> None:
        """停止飞书适配器"""
        self._logger.info("飞书适配器已停止")

    async def handle_message(self, message_data: dict[str, Any]) -> dict[str, Any]:
        """处理飞书消息

        Args:
            message_data: 飞书消息数据

        Returns:
            回复消息
        """
        content = ""
        events = message_data.get("event", {})
        msg_type = events.get("message", {}).get("message_type", "text")
        msg_content = events.get("message", {}).get("content", "{}")

        if msg_type == "text":
            import json
            try:
                content_data = (
                    json.loads(msg_content) if isinstance(msg_content, str) else msg_content
                )
                content = content_data.get("text", "")
            except (json.JSONDecodeError, AttributeError):
                content = str(msg_content)

        sender_id = events.get("sender", {}).get("sender_id", {}).get("user_id", "")

        from agent_infra_access.converters.rest_api import RestAPIMessage
        from agent_infra_access.models import User

        channel_message = RestAPIMessage(content=content, metadata={"source": "feishu"})
        user = User(id=sender_id)

        response, session = await self._routing_engine.process_channel_message(
            channel_type=ChannelType.WEB_PORTAL,
            channel_message=channel_message,
            user=user,
        )

        reply_content = response.content if hasattr(response, 'content') else str(response)

        return {
            "msg_type": "text",
            "content": reply_content,
        }
