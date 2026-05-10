from typing import Any, Dict, List, Optional

import structlog

from .base import BaseRelationalStore

logger = structlog.stdlib.get_logger(__name__)

try:
    import asyncpg
    _ASYNCPG_AVAILABLE = True
except ImportError:
    _ASYNCPG_AVAILABLE = False

try:
    import psycopg
    _PSYCOPG_AVAILABLE = True
except ImportError:
    _PSYCOPG_AVAILABLE = False


class PostgreSQLStore(BaseRelationalStore):
    """PostgreSQL 关系型数据库存储"""

    def __init__(self, connection_url: str) -> None:
        self.connection_url = connection_url
        self._pool: Any = None
        self._available = _ASYNCPG_AVAILABLE or _PSYCOPG_AVAILABLE

        if not self._available:
            logger.warning("asyncpg 和 psycopg 均未安装，PostgreSQL 存储将使用模拟模式")

    async def connect(self) -> None:
        """建立数据库连接池"""
        if not self._available:
            logger.warning("数据库驱动未安装，跳过连接")
            return

        if _ASYNCPG_AVAILABLE:
            self._pool = await asyncpg.create_pool(self.connection_url)
            logger.info("已使用 asyncpg 建立 PostgreSQL 连接池")
        elif _PSYCOPG_AVAILABLE:
            self._pool = await psycopg.AsyncConnection.connect(self.connection_url)
            logger.info("已使用 psycopg 建立 PostgreSQL 连接")

    async def close(self) -> None:
        """关闭数据库连接"""
        if self._pool is not None:
            if _ASYNCPG_AVAILABLE and hasattr(self._pool, "close"):
                await self._pool.close()
            elif _PSYCOPG_AVAILABLE and hasattr(self._pool, "close"):
                await self._pool.close()
            self._pool = None

    async def execute(self, query: str, params: Optional[Dict[str, Any]] = None) -> None:
        """执行 SQL 语句"""
        if not self._available or self._pool is None:
            logger.warning("PostgreSQL 未连接，跳过执行", query=query[:50])
            return

        if _ASYNCPG_AVAILABLE and hasattr(self._pool, "acquire"):
            async with self._pool.acquire() as conn:
                await conn.execute(query, *(params.values() if params else ()))
        else:
            async with self._pool.cursor() as cur:
                await cur.execute(query, params)

    async def fetch_one(self, query: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """查询单条记录"""
        if not self._available or self._pool is None:
            logger.warning("PostgreSQL 未连接，返回 None", query=query[:50])
            return None

        if _ASYNCPG_AVAILABLE and hasattr(self._pool, "acquire"):
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(query, *(params.values() if params else ()))
                if row:
                    return dict(row)
                return None
        else:
            async with self._pool.cursor() as cur:
                await cur.execute(query, params)
                row = await cur.fetchone()
                if row:
                    return dict(row)
                return None

    async def fetch_all(self, query: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """查询多条记录"""
        if not self._available or self._pool is None:
            logger.warning("PostgreSQL 未连接，返回空列表", query=query[:50])
            return []

        if _ASYNCPG_AVAILABLE and hasattr(self._pool, "acquire"):
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(query, *(params.values() if params else ()))
                return [dict(row) for row in rows]
        else:
            async with self._pool.cursor() as cur:
                await cur.execute(query, params)
                rows = await cur.fetchall()
                return [dict(row) for row in rows]
