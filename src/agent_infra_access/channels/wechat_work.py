"""企业微信渠道适配器"""
from typing import Any, Dict, Optional

import structlog

from agent_infra_access.routing.engine import RoutingEngine
from agent_infra_access.models import ChannelType

logger = structlog.get_logger(__name__)


class WeChatWorkChannelAdapter:
    """企业微信渠道适配器

    处理企业微信机器人的消息接收和回复
    """

    def __init__(self, settings: Any, routing_engine: RoutingEngine):
        self._settings = settings
        self._routing_engine = routing_engine
        self._logger = logger.bind(component="WeChatWorkChannelAdapter")

    async def start(self) -> None:
        """启动企业微信适配器"""
        self._logger.info("企业微信适配器已启动")

    async def stop(self) -> None:
        """停止企业微信适配器"""
        self._logger.info("企业微信适配器已停止")

    async def handle_message(self, message_data: Dict[str, Any]) -> Dict[str, Any]:
        """处理企业微信消息

        Args:
            message_data: 企业微信消息数据

        Returns:
            回复消息
        """
        content = message_data.get("Content", "")
        sender_id = message_data.get("FromUserName", "")

        from agent_infra_access.converters.rest_api import RestAPIMessage
        from agent_infra_access.models import User

        channel_message = RestAPIMessage(content=content, metadata={"source": "wechat_work"})
        user = User(id=sender_id)

        response, session = await self._routing_engine.process_channel_message(
            channel_type=ChannelType.WEB_PORTAL,
            channel_message=channel_message,
            user=user,
        )

        reply_content = response.content if hasattr(response, 'content') else str(response)

        return {
            "MsgType": "text",
            "Content": reply_content,
        }
