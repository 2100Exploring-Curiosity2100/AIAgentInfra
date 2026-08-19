"""平台白名单安全机制

灵感来源：OpenClaw allowed_channels / allowed_chats / allowed_rooms
HermesAgent v0.20.3 平台级白名单
核心能力：按渠道/聊天室/房间粒度控制消息来源，拒绝未授权的交互
"""
from enum import Enum
from typing import Any

import structlog

from agent_infra_access.models import ChannelType

logger = structlog.get_logger(__name__)


class AllowlistAction(str, Enum):
    """白名单动作"""
    ALLOW = "allow"
    DENY = "deny"
    SILENT_DROP = "silent_drop"


class ChannelAllowlistConfig:
    """渠道白名单配置"""

    def __init__(
        self,
        enabled: bool = True,
        default_action: AllowlistAction = AllowlistAction.DENY,
    ):
        self.enabled = enabled
        self.default_action = default_action
        self._allowed_channels: dict[ChannelType, set[str]] = {}
        self._denied_channels: dict[ChannelType, set[str]] = {}
        self._allowed_users: set[str] = set()
        self._denied_users: set[str] = set()
        self._allowed_chats: dict[ChannelType, set[str]] = {}
        self._denied_chats: dict[ChannelType, set[str]] = {}

    def allow_channel(self, channel_type: ChannelType, channel_id: str) -> None:
        """允许特定渠道 ID"""
        if channel_type not in self._allowed_channels:
            self._allowed_channels[channel_type] = set()
        self._allowed_channels[channel_type].add(channel_id)

    def deny_channel(self, channel_type: ChannelType, channel_id: str) -> None:
        """拒绝特定渠道 ID"""
        if channel_type not in self._denied_channels:
            self._denied_channels[channel_type] = set()
        self._denied_channels[channel_type].add(channel_id)

    def allow_user(self, user_id: str) -> None:
        """允许特定用户"""
        self._allowed_users.add(user_id)

    def deny_user(self, user_id: str) -> None:
        """拒绝特定用户"""
        self._denied_users.add(user_id)

    def allow_chat(self, channel_type: ChannelType, chat_id: str) -> None:
        """允许特定聊天/房间"""
        if channel_type not in self._allowed_chats:
            self._allowed_chats[channel_type] = set()
        self._allowed_chats[channel_type].add(chat_id)

    def deny_chat(self, channel_type: ChannelType, chat_id: str) -> None:
        """拒绝特定聊天/房间"""
        if channel_type not in self._denied_chats:
            self._denied_chats[channel_type] = set()
        self._denied_chats[channel_type].add(chat_id)

    @property
    def allowed_channels(self) -> dict[ChannelType, set[str]]:
        return self._allowed_channels

    @property
    def denied_channels(self) -> dict[ChannelType, set[str]]:
        return self._denied_channels

    @property
    def allowed_users(self) -> set[str]:
        return self._allowed_users

    @property
    def denied_users(self) -> set[str]:
        return self._denied_users

    @property
    def allowed_chats(self) -> dict[ChannelType, set[str]]:
        return self._allowed_chats

    @property
    def denied_chats(self) -> dict[ChannelType, set[str]]:
        return self._denied_chats


class ChannelAllowlistGuard:
    """渠道白名单守卫

    在消息处理管线中检查消息来源是否在白名单内，
    不在白名单内的消息将被拒绝或静默丢弃

    安全策略（优先级从高到低）：
    1. 用户黑名单：明确拒绝的用户
    2. 用户白名单：如果设置了白名单，只允许白名单内的用户
    3. 聊天/房间黑名单：明确拒绝的聊天
    4. 聊天/房间白名单：如果设置了白名单，只允许白名单内的聊天
    5. 渠道黑名单：明确拒绝的渠道 ID
    6. 渠道白名单：如果设置了白名单，只允许白名单内的渠道 ID
    7. 默认策略：允许或拒绝
    """

    def __init__(self, config: ChannelAllowlistConfig | None = None):
        self._config = config or ChannelAllowlistConfig()
        self._logger = logger.bind(component="ChannelAllowlistGuard")

    def check(
        self,
        channel_type: ChannelType,
        channel_id: str,
        user_id: str,
        chat_id: str | None = None,
    ) -> AllowlistAction:
        """检查消息是否被允许

        返回 ALLOW、DENY 或 SILENT_DROP
        """
        if not self._config.enabled:
            return AllowlistAction.ALLOW

        # 1. 用户黑名单
        if user_id in self._config.denied_users:
            self._logger.info("用户在黑名单中", user_id=user_id, channel=channel_type.value)
            return AllowlistAction.DENY

        # 2. 用户白名单
        if self._config.allowed_users and user_id not in self._config.allowed_users:
            self._logger.info("用户不在白名单中", user_id=user_id, channel=channel_type.value)
            return AllowlistAction.SILENT_DROP

        # 3. 聊天/房间黑名单
        if chat_id and channel_type in self._config.denied_chats:
            if chat_id in self._config.denied_chats[channel_type]:
                self._logger.info("聊天在黑名单中", chat_id=chat_id, channel=channel_type.value)
                return AllowlistAction.DENY

        # 4. 聊天/房间白名单
        if chat_id and channel_type in self._config.allowed_chats:
            if chat_id not in self._config.allowed_chats[channel_type]:
                self._logger.info("聊天不在白名单中", chat_id=chat_id, channel=channel_type.value)
                return AllowlistAction.SILENT_DROP

        # 5. 渠道黑名单
        if channel_type in self._config.denied_channels:
            if channel_id in self._config.denied_channels[channel_type]:
                self._logger.info(
                    "渠道在黑名单中", channel_id=channel_id, channel=channel_type.value
                )
                return AllowlistAction.DENY

        # 6. 渠道白名单
        if channel_type in self._config.allowed_channels:
            if channel_id not in self._config.allowed_channels[channel_type]:
                self._logger.info(
                    "渠道不在白名单中", channel_id=channel_id, channel=channel_type.value
                )
                return AllowlistAction.SILENT_DROP

        # 7. 默认策略
        return self._config.default_action

    def is_allowed(
        self,
        channel_type: ChannelType,
        channel_id: str,
        user_id: str,
        chat_id: str | None = None,
    ) -> bool:
        """简化版检查，返回布尔值"""
        return self.check(channel_type, channel_id, user_id, chat_id) == AllowlistAction.ALLOW

    def get_config_summary(self) -> dict[str, Any]:
        """获取配置摘要"""
        return {
            "enabled": self._config.enabled,
            "default_action": self._config.default_action.value,
            "allowed_channels": {
                ct.value: list(ids) for ct, ids in self._config.allowed_channels.items()
            },
            "denied_channels": {
                ct.value: list(ids) for ct, ids in self._config.denied_channels.items()
            },
            "allowed_users_count": len(self._config.allowed_users),
            "denied_users_count": len(self._config.denied_users),
            "allowed_chats": {
                ct.value: list(ids) for ct, ids in self._config.allowed_chats.items()
            },
            "denied_chats": {
                ct.value: list(ids) for ct, ids in self._config.denied_chats.items()
            },
        }
