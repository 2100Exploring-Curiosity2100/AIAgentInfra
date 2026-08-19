"""嵌入向量缓存

提供 EmbeddingCache：内存 LRU + TTL 缓存，可选 Redis 后端（不可用或出错时
自动降级为内存实现），用于避免重复计算嵌入向量。
"""

import hashlib
import json
import time
from collections import OrderedDict
from typing import Any

import structlog

try:
    import redis.asyncio as aioredis
    _REDIS_AVAILABLE = True
except ImportError:
    _REDIS_AVAILABLE = False

logger = structlog.get_logger(__name__)


class EmbeddingCache:
    """嵌入向量缓存：内存 LRU + TTL，可选 Redis 后端（降级内存实现）"""

    def __init__(
        self,
        max_size: int = 1024,
        ttl_seconds: float = 3600.0,
        redis_url: str | None = None,
        key_prefix: str = "embedding_cache",
    ) -> None:
        self._max_size = max_size
        self._ttl_seconds = ttl_seconds
        self._key_prefix = key_prefix
        # 内存 LRU：key -> (embedding, 过期时间戳)
        self._store: OrderedDict[str, tuple[list[float], float]] = OrderedDict()
        self._redis_client: Any = None
        self.hits: int = 0
        self.misses: int = 0

        if redis_url and _REDIS_AVAILABLE:
            try:
                self._redis_client = aioredis.from_url(redis_url)
                logger.info("嵌入缓存使用 Redis 后端", redis_url=redis_url)
            except Exception as e:
                logger.warning("Redis 客户端创建失败，降级为内存缓存", error=str(e))
                self._redis_client = None
        elif redis_url:
            logger.warning("redis 库不可用，降级为内存缓存")

    @staticmethod
    def _make_key(text: str) -> str:
        """基于文本内容生成定长缓存键"""
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    async def get(self, text: str) -> list[float] | None:
        """获取缓存的嵌入向量，未命中或已过期返回 None"""
        key = self._make_key(text)

        if self._redis_client is not None:
            cached = await self._redis_get(key)
            if cached is not None:
                self.hits += 1
                return cached
            if self._redis_client is not None:
                # Redis 正常但未命中
                self.misses += 1
                return None

        entry = self._store.get(key)
        if entry is None:
            self.misses += 1
            return None
        embedding, expire_at = entry
        if time.monotonic() > expire_at:
            del self._store[key]
            self.misses += 1
            return None
        self._store.move_to_end(key)
        self.hits += 1
        return embedding

    async def put(self, text: str, embedding: list[float]) -> None:
        """写入嵌入向量缓存，超出容量时按 LRU 淘汰"""
        key = self._make_key(text)

        if self._redis_client is not None:
            if await self._redis_put(key, embedding):
                return

        self._store[key] = (embedding, time.monotonic() + self._ttl_seconds)
        self._store.move_to_end(key)
        while len(self._store) > self._max_size:
            self._store.popitem(last=False)

    async def _redis_get(self, key: str) -> list[float] | None:
        """从 Redis 读取，出错时降级为内存缓存"""
        try:
            raw = await self._redis_client.get(f"{self._key_prefix}:{key}")
            if raw is None:
                return None
            return [float(x) for x in json.loads(raw)]
        except Exception as e:
            logger.warning("Redis 读取失败，降级为内存缓存", error=str(e))
            self._redis_client = None
            return None

    async def _redis_put(self, key: str, embedding: list[float]) -> bool:
        """写入 Redis，出错时降级为内存缓存"""
        try:
            await self._redis_client.set(
                f"{self._key_prefix}:{key}",
                json.dumps(embedding),
                ex=max(int(self._ttl_seconds), 1),
            )
            return True
        except Exception as e:
            logger.warning("Redis 写入失败，降级为内存缓存", error=str(e))
            self._redis_client = None
            return False

    def size(self) -> int:
        """当前内存缓存条目数"""
        return len(self._store)

    def clear(self) -> None:
        """清空内存缓存并重置统计"""
        self._store.clear()
        self.hits = 0
        self.misses = 0
