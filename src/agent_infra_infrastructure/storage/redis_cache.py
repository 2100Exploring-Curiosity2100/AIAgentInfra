from typing import Any, Dict, Optional

import structlog

from .base import BaseCacheStore

logger = structlog.stdlib.get_logger(__name__)

try:
    import redis.asyncio as aioredis
    _REDIS_AVAILABLE = True
except ImportError:
    _REDIS_AVAILABLE = False


class RedisCacheStore(BaseCacheStore):
    """Redis 缓存存储"""

    def __init__(self, redis_url: str, default_ttl: int = 3600) -> None:
        self.redis_url = redis_url
        self.default_ttl = default_ttl
        self._client: Any = None

        if not _REDIS_AVAILABLE:
            logger.warning("redis 未安装，Redis 缓存将使用模拟模式")

    async def connect(self) -> None:
        """建立 Redis 连接"""
        if not _REDIS_AVAILABLE:
            logger.warning("redis 库未安装，跳过连接")
            return

        self._client = aioredis.from_url(self.redis_url)
        logger.info("已建立 Redis 连接", url=self.redis_url)

    async def close(self) -> None:
        """关闭 Redis 连接"""
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def get(self, key: str) -> Optional[str]:
        """获取缓存值"""
        if not _REDIS_AVAILABLE or self._client is None:
            logger.warning("Redis 未连接，返回 None", key=key)
            return None

        value = await self._client.get(key)
        if value is not None:
            return value.decode("utf-8") if isinstance(value, bytes) else value
        return None

    async def set(self, key: str, value: str, ttl: Optional[int] = None) -> None:
        """设置缓存值"""
        if not _REDIS_AVAILABLE or self._client is None:
            logger.warning("Redis 未连接，跳过设置", key=key)
            return

        effective_ttl = ttl or self.default_ttl
        await self._client.set(key, value, ex=effective_ttl)

    async def delete(self, key: str) -> None:
        """删除缓存值"""
        if not _REDIS_AVAILABLE or self._client is None:
            logger.warning("Redis 未连接，跳过删除", key=key)
            return

        await self._client.delete(key)
