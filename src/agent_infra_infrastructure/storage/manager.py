from typing import Any, Dict, List, Optional

import structlog

from ..models import StorageConfig
from .base import BaseCacheStore, BaseRelationalStore
from .postgresql import PostgreSQLStore
from .redis_cache import RedisCacheStore

logger = structlog.stdlib.get_logger(__name__)


class StorageManager:
    """存储管理器，统一管理关系型数据库和缓存存储"""

    def __init__(self, config: StorageConfig) -> None:
        self.config = config
        self._relational: Optional[BaseRelationalStore] = None
        self._cache: Optional[BaseCacheStore] = None

    async def initialize(self) -> None:
        """初始化所有存储连接"""
        if self.config.postgres_url:
            self._relational = PostgreSQLStore(self.config.postgres_url)
            await self._relational.connect()
            logger.info("已初始化 PostgreSQL 存储")

        if self.config.redis_url:
            self._cache = RedisCacheStore(
                redis_url=self.config.redis_url,
                default_ttl=self.config.redis_ttl,
            )
            await self._cache.connect()
            logger.info("已初始化 Redis 缓存")

    async def close(self) -> None:
        """关闭所有存储连接"""
        if self._relational:
            await self._relational.close()
            logger.info("已关闭 PostgreSQL 存储")
        if self._cache:
            await self._cache.close()
            logger.info("已关闭 Redis 缓存")

    @property
    def relational(self) -> Optional[BaseRelationalStore]:
        """获取关系型数据库存储"""
        return self._relational

    @property
    def cache(self) -> Optional[BaseCacheStore]:
        """获取缓存存储"""
        return self._cache

    async def execute(self, query: str, params: Optional[Dict[str, Any]] = None) -> None:
        """执行 SQL 语句"""
        if self._relational:
            await self._relational.execute(query, params)
        else:
            logger.warning("关系型数据库未配置，跳过执行")

    async def fetch_one(self, query: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """查询单条记录"""
        if self._relational:
            return await self._relational.fetch_one(query, params)
        logger.warning("关系型数据库未配置，返回 None")
        return None

    async def fetch_all(self, query: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """查询多条记录"""
        if self._relational:
            return await self._relational.fetch_all(query, params)
        logger.warning("关系型数据库未配置，返回空列表")
        return []

    async def cache_get(self, key: str) -> Optional[str]:
        """获取缓存值"""
        if self._cache:
            return await self._cache.get(key)
        logger.warning("缓存未配置，返回 None")
        return None

    async def cache_set(self, key: str, value: str, ttl: Optional[int] = None) -> None:
        """设置缓存值"""
        if self._cache:
            await self._cache.set(key, value, ttl)
        else:
            logger.warning("缓存未配置，跳过设置")

    async def cache_delete(self, key: str) -> None:
        """删除缓存值"""
        if self._cache:
            await self._cache.delete(key)
        else:
            logger.warning("缓存未配置，跳过删除")
