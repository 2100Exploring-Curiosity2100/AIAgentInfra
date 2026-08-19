"""特性开关（Feature Flag）模块

支持按用户白名单与一致性哈希百分比灰度放量
"""
import hashlib
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class FeatureFlag(BaseModel):
    """特性开关模型"""
    name: str = Field(..., description="开关名称（唯一标识）")
    enabled: bool = Field(False, description="是否启用")
    rollout_percentage: float = Field(0.0, ge=0.0, le=100.0, description="灰度放量百分比（0-100）")
    user_allowlist: list[str] = Field(default_factory=list, description="用户白名单（直接命中）")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


def _consistent_bucket(flag_name: str, user_id: str) -> int:
    """一致性哈希分桶：md5(flag_name:user_id) 取模 100，保证同一用户结果稳定"""
    digest = hashlib.md5(f"{flag_name}:{user_id}".encode()).hexdigest()
    return int(digest, 16) % 100


class FeatureFlagStore:
    """特性开关存储与判定"""

    def __init__(self) -> None:
        self._flags: dict[str, FeatureFlag] = {}

    def set_flag(self, flag: FeatureFlag) -> None:
        """设置特性开关

        Args:
            flag: 特性开关对象
        """
        self._flags[flag.name] = flag
        logger.info("特性开关已设置", flag=flag.name, enabled=flag.enabled)

    def get_flag(self, name: str) -> FeatureFlag | None:
        """获取特性开关

        Args:
            name: 开关名称

        Returns:
            特性开关对象，不存在则为 None
        """
        return self._flags.get(name)

    def delete_flag(self, name: str) -> None:
        """删除特性开关

        Args:
            name: 开关名称
        """
        if name in self._flags:
            del self._flags[name]
            logger.info("特性开关已删除", flag=name)

    def list_flags(self) -> list[FeatureFlag]:
        """列出所有特性开关

        Returns:
            特性开关列表
        """
        return list(self._flags.values())

    def is_enabled(self, flag_name: str, user_id: str | None = None) -> bool:
        """判定特性开关对指定用户是否生效

        判定顺序：
        1. flag 不存在 -> False
        2. enabled=False -> False
        3. 用户在白名单 -> True
        4. user_id 为 None -> 仅当 rollout_percentage>=100 才 True
        5. 一致性哈希分桶 < rollout_percentage -> True

        Args:
            flag_name: 开关名称
            user_id: 用户ID

        Returns:
            是否生效
        """
        flag = self._flags.get(flag_name)
        if flag is None:
            return False
        if not flag.enabled:
            return False
        if user_id is not None and user_id in flag.user_allowlist:
            return True
        if user_id is None:
            return flag.rollout_percentage >= 100.0
        return _consistent_bucket(flag_name, user_id) < flag.rollout_percentage
