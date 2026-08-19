from typing import Any

import structlog

logger = structlog.get_logger(__name__)


class ContextInjector:
    """上下文注入器

    负责将 Channel/Session Context 注入到工具执行上下文
    """

    def __init__(self):
        self._context_holders: dict[str, Any] = {}

    def register_context(self, session_id: str, context: Any) -> None:
        """注册会话上下文

        Args:
            session_id: 会话ID
            context: 上下文对象
        """
        self._context_holders[session_id] = context
        logger.debug("上下文已注册", session_id=session_id)

    def unregister_context(self, session_id: str) -> None:
        """注销会话上下文

        Args:
            session_id: 会话ID
        """
        if session_id in self._context_holders:
            del self._context_holders[session_id]
            logger.debug("上下文已注销", session_id=session_id)

    def get_context(self, session_id: str) -> Any | None:
        """获取会话上下文

        Args:
            session_id: 会话ID

        Returns:
            上下文对象，不存在返回None
        """
        return self._context_holders.get(session_id)

    def inject_to_tool_params(
        self,
        session_id: str,
        tool_name: str,
        params: dict[str, Any],
        include_channel_info: bool = True,
        include_user_info: bool = True,
    ) -> dict[str, Any]:
        """注入上下文到工具参数

        Args:
            session_id: 会话ID
            tool_name: 工具名称
            params: 原始工具参数
            include_channel_info: 是否包含渠道信息
            include_user_info: 是否包含用户信息

        Returns:
            注入上下文后的工具参数
        """
        context = self._context_holders.get(session_id)

        if context is None:
            logger.warning("未找到会话上下文，使用默认参数", session_id=session_id)
            return params

        injected_params = params.copy()

        if include_channel_info:
            channel_value = context.channel_type
            if hasattr(channel_value, 'value'):
                channel_value = channel_value.value
            injected_params["_channel"] = channel_value

        if include_user_info and context.user_id:
            injected_params["_user_id"] = context.user_id
            injected_params["_user_name"] = context.user_name
            injected_params["_user_roles"] = context.user_roles

        injected_params["_session_id"] = session_id
        injected_params["_metadata"] = context.metadata

        logger.debug(
            "上下文已注入到工具参数",
            session_id=session_id,
            tool_name=tool_name,
            injected_keys=["_channel", "_user_id", "_session_id"]
        )

        return injected_params

    def inject_to_channel(self, channel: Any, session_id: str) -> None:
        """注入上下文到渠道

        Args:
            channel: 渠道实例
            session_id: 会话ID
        """
        context = self._context_holders.get(session_id)

        if context is None:
            logger.warning("未找到会话上下文", session_id=session_id)
            return

        if hasattr(channel, 'set_context'):
            channel.set_context(context)
            logger.debug(
                "上下文已注入到渠道", session_id=session_id, channel=type(channel).__name__
            )

    def build_execution_dict(self, session_id: str) -> dict[str, Any]:
        """构建执行字典

        从会话上下文构建一个可供工具执行的字典

        Args:
            session_id: 会话ID

        Returns:
            执行上下文字典
        """
        context = self._context_holders.get(session_id)

        if context is None:
            return {
                "session_id": session_id,
                "error": "context_not_found",
            }

        return context.to_tool_context()

    def clear_all(self) -> None:
        """清除所有上下文"""
        self._context_holders.clear()
        logger.info("所有上下文已清除")
