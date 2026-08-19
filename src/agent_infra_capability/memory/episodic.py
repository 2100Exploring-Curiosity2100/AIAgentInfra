import time

import structlog

from ..models import MemoryItem
from .base import BaseMemory

logger = structlog.get_logger(__name__)


class EpisodicMemory(BaseMemory):
    """情景记忆，支持Redis后端（不可用时回退到内存），基于时间的检索，支持TTL"""

    def __init__(self, ttl: int = 3600, redis_url: str | None = None):
        self._ttl = ttl
        self._redis_url = redis_url
        self._redis = None
        self._fallback_store: dict[str, tuple[MemoryItem, float]] = {}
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

    async def retrieve(self, key: str) -> MemoryItem | None:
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

    def _iter_non_expired(self) -> list[MemoryItem]:
        """遍历内存回退存储，返回未过期条目并就地清理过期键（O13 去重）

        统一 list_all / search / cleanup_expired 三处的过期清理重复逻辑。
        """
        current_time = time.time()
        items: list[MemoryItem] = []
        expired_keys = []
        for key, entry in self._fallback_store.items():
            item, expire_at = entry if isinstance(entry, tuple) else (entry, current_time)
            if current_time > expire_at:
                expired_keys.append(key)
                continue
            items.append(item)
        for key in expired_keys:
            del self._fallback_store[key]
        return items

    async def list_all(self) -> list[MemoryItem]:
        """返回全部条目（用于按会话检索/倒带）

        合并 Redis 与内存回退存储（后者在 Redis 写入失败时兜底），
        并过滤已过期条目，确保 snapshot_session / rewind_session 不漏项。
        """
        # 注意：本类故意不覆写 BaseMemory.get_many。get_many 默认走 list_all，
        # 是因为 Redis 场景下的条目需要完整扫描才能保证不漏数据（O11 权衡）：
        # 仅在内存回退层做精确索引会漏掉 Redis 中的条目，故保持全量回退实现。
        items: list[MemoryItem] = []
        if self._use_redis and self._redis:
            try:
                keys = await self._redis.keys("episodic:*")
                for k in keys:
                    raw = await self._redis.get(k)
                    if raw:
                        items.append(MemoryItem.model_validate_json(raw))
            except Exception as e:
                logger.warning("Redis列出失败，仅返回内存回退数据", error=str(e))

        # 合并内存回退存储（Redis 写入失败兜底），过期项由 _iter_non_expired 清理
        items.extend(self._iter_non_expired())
        return items

    async def search(self, query: str, top_k: int = 5) -> list[MemoryItem]:
        """搜索情景记忆（简单关键词匹配，过滤过期条目）"""
        query_lower = query.lower()
        results = [
            item for item in self._iter_non_expired()
            if query_lower in item.content.lower()
        ]
        return results[:top_k]

    async def delete(self, key: str) -> bool:
        """按 key 删除情景记忆条目（用于会话倒带）；返回是否删除成功"""
        if self._use_redis and self._redis:
            try:
                await self._redis.delete(f"episodic:{key}")
                return True
            except Exception as e:
                logger.warning("Redis删除失败，尝试内存回退", error=str(e))
        if key in self._fallback_store:
            del self._fallback_store[key]
            return True
        return False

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
        """清理过期的内存回退存储条目（复用 _iter_non_expired 的清理逻辑）"""
        before = len(self._fallback_store)
        self._iter_non_expired()
        removed = before - len(self._fallback_store)
        if removed:
            logger.info("清理过期情景记忆", count=removed)
        return removed
