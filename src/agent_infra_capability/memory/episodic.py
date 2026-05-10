import time
from typing import Dict, List, Optional, Tuple

import structlog

from .base import BaseMemory
from ..models import MemoryItem, MemoryType

logger = structlog.get_logger(__name__)


class EpisodicMemory(BaseMemory):
    """情景记忆，支持Redis后端（不可用时回退到内存），基于时间的检索，支持TTL"""

    def __init__(self, ttl: int = 3600, redis_url: Optional[str] = None):
        self._ttl = ttl
        self._redis_url = redis_url
        self._redis = None
        self._fallback_store: Dict[str, Tuple[MemoryItem, float]] = {}
        self._use_redis = False

        if redis_url:
            try:
                import redis.asyncio as aioredis
                self._redis = aioredis.from_url(redis_url)
                self._use_redis = True
                logger.info("情景记忆使用Redis后端", redis_url=redis_url)
            except ImportError:
                logger.warning("redis包未安装，回退到内存存储")
            except Exception as e:
                logger.warning("Redis连接失败，回退到内存存储", error=str(e))

    async def store(self, key: str, item: MemoryItem) -> None:
        """存储情景记忆"""
        if self._use_redis and self._redis:
            try:
                import json
                await self._redis.setex(
                    f"episodic:{key}",
                    self._ttl,
                    item.model_dump_json(),
                )
                logger.debug("情景记忆存储到Redis", key=key)
                return
            except Exception as e:
                logger.warning("Redis写入失败，回退到内存", error=str(e))

        self._fallback_store[key] = (item, time.time() + self._ttl)
        logger.debug("情景记忆存储到内存", key=key)

    async def retrieve(self, key: str) -> Optional[MemoryItem]:
        """检索情景记忆"""
        if self._use_redis and self._redis:
            try:
                data = await self._redis.get(f"episodic:{key}")
                if data:
                    return MemoryItem.model_validate_json(data)
                return None
            except Exception as e:
                logger.warning("Redis读取失败，回退到内存", error=str(e))

        entry = self._fallback_store.get(key)
        if entry is None:
            return None
        item, expire_at = entry
        if time.time() > expire_at:
            del self._fallback_store[key]
            return None
        return item

    async def search(self, query: str, top_k: int = 5) -> List[MemoryItem]:
        """搜索情景记忆（简单关键词匹配，过滤过期条目）"""
        results = []
        query_lower = query.lower()
        current_time = time.time()

        expired_keys = []
        for key, (item, expire_at) in self._fallback_store.items():
            if current_time > expire_at:
                expired_keys.append(key)
                continue
            if query_lower in item.content.lower():
                results.append(item)
            if len(results) >= top_k:
                break

        for key in expired_keys:
            del self._fallback_store[key]

        return results

    async def clear(self) -> None:
        """清空情景记忆"""
        if self._use_redis and self._redis:
            try:
                async for key in self._redis.scan_iter("episodic:*"):
                    await self._redis.delete(key)
            except Exception as e:
                logger.warning("Redis清空失败", error=str(e))

        self._fallback_store.clear()
        logger.info("情景记忆已清空")

    async def cleanup_expired(self) -> int:
        """清理过期的内存回退存储条目"""
        current_time = time.time()
        expired_keys = [
            key for key, (_, expire_at) in self._fallback_store.items()
            if current_time > expire_at
        ]
        for key in expired_keys:
            del self._fallback_store[key]
        if expired_keys:
            logger.info("清理过期情景记忆", count=len(expired_keys))
        return len(expired_keys)
