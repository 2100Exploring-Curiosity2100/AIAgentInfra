"""SQLite checkpoint saver 工厂。

优先使用 langgraph-checkpoint-sqlite 提供的 AsyncSqliteSaver 实现真实持久化；
未安装该可选依赖时降级为 InMemorySaver 并输出告警日志。
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import AsyncIterator, Sequence
from typing import Any

import structlog
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.memory import InMemorySaver

try:
    import aiosqlite
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    HAS_SQLITE_SAVER = True
except ImportError:
    HAS_SQLITE_SAVER = False

logger = structlog.get_logger(__name__)


class LazyAsyncSqliteSaver(BaseCheckpointSaver[str]):
    """惰性 AsyncSqliteSaver 包装。

    AsyncSqliteSaver 的构造要求处于运行中的事件循环内（官方推荐用法是
    async context manager），无法在同步工厂函数中直接创建，因此延迟到
    首次异步调用时才建立 aiosqlite 连接。

    约束：仅支持异步方法（aget_tuple/alist/aput/aput_writes/adelete_thread），
    与项目全 async 的工作流调用方式一致；同步方法沿用基类语义抛出
    NotImplementedError。使用完毕可调用 aclose() 释放数据库连接。
    """

    def __init__(self, db_path: str) -> None:
        super().__init__()
        self._db_path = db_path
        self._conn: aiosqlite.Connection | None = None
        self._saver: AsyncSqliteSaver | None = None
        self._init_lock = asyncio.Lock()

    async def _ensure_saver(self) -> AsyncSqliteSaver:
        """在事件循环内惰性创建底层 saver 与 aiosqlite 连接

        aiosqlite.connect() 返回的连接对象必须 await 才会真正启动后台线程并
        建立数据库连接，否则连接是否可用取决于下游库是否补做初始化，不可依赖。
        """
        async with self._init_lock:
            if self._saver is None:
                self._conn = await aiosqlite.connect(self._db_path)
                self._saver = AsyncSqliteSaver(self._conn)
                logger.info("SQLite checkpoint 连接已建立", db_path=self._db_path)
        return self._saver

    async def aclose(self) -> None:
        """关闭底层数据库连接，释放资源（关闭后下次调用会重建连接）"""
        async with self._init_lock:
            if self._conn is not None:
                await self._conn.close()
                self._conn = None
                self._saver = None

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        saver = await self._ensure_saver()
        return await saver.aget_tuple(config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        saver = await self._ensure_saver()
        async for item in saver.alist(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        saver = await self._ensure_saver()
        return await saver.aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        saver = await self._ensure_saver()
        await saver.aput_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        saver = await self._ensure_saver()
        await saver.adelete_thread(thread_id)

    def get_next_version(self, current: str | None, channel: None) -> str:
        """生成单调递增的通道版本号，与 AsyncSqliteSaver 的格式保持一致"""
        if current is None:
            current_v = 0
        else:
            current_v = int(current.split(".")[0])
        next_v = current_v + 1
        next_h = random.random()
        return f"{next_v:032}.{next_h:016}"


def create_sqlite_checkpointer(
    db_path: str = ":memory:",
) -> BaseCheckpointSaver:
    """创建 SQLite checkpoint saver。

    - 已安装 langgraph-checkpoint-sqlite 且 db_path 为文件路径时，返回
      惰性包装的 AsyncSqliteSaver（真实 SQLite 持久化，仅支持异步方法）。
    - db_path 为 ":memory:" 时内存库不具备跨进程持久化价值，直接使用
      InMemorySaver（同时兼容同步与异步调用）。
    - 未安装可选依赖时降级为 InMemorySaver 并输出告警日志。
    """
    if not HAS_SQLITE_SAVER:
        logger.warning(
            "未安装 langgraph-checkpoint-sqlite，SQLite checkpoint 降级为内存实现，"
            "进程重启后检查点将丢失；可安装 checkpoint extras 启用真实持久化",
            db_path=db_path,
        )
        return InMemorySaver()

    if db_path == ":memory:":
        return InMemorySaver()

    return LazyAsyncSqliteSaver(db_path)
