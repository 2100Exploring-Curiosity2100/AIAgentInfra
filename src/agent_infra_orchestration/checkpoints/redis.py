"""Redis checkpoint saver 工厂。

优先使用 langgraph-checkpoint-redis 提供的 AsyncRedisSaver 实现真实持久化；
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
    from langgraph.checkpoint.redis.aio import AsyncRedisSaver

    HAS_REDIS_SAVER = True
except ImportError:
    HAS_REDIS_SAVER = False

logger = structlog.get_logger(__name__)


class LazyAsyncRedisSaver(BaseCheckpointSaver[str]):
    """惰性 AsyncRedisSaver 包装。

    AsyncRedisSaver 构造阶段不建立网络连接，但需要在事件循环内执行
    asetup() 创建检查点索引，故延迟到首次异步调用时初始化；
    namespace 通过 Redis key 前缀实现隔离。

    约束：仅支持异步方法（aget_tuple/alist/aput/aput_writes/adelete_thread），
    与项目全 async 的工作流调用方式一致；同步方法沿用基类语义抛出
    NotImplementedError。使用完毕可调用 aclose() 释放连接。
    """

    def __init__(self, url: str, namespace: str | None = None) -> None:
        super().__init__()
        prefix = f"{namespace}:checkpoint" if namespace else "checkpoint"
        write_prefix = f"{namespace}:checkpoint_write" if namespace else "checkpoint_write"
        self._saver = AsyncRedisSaver(
            redis_url=url,
            checkpoint_prefix=prefix,
            checkpoint_write_prefix=write_prefix,
        )
        self._init_lock = asyncio.Lock()
        self._ready = False

    async def _ensure_ready(self) -> AsyncRedisSaver:
        """在事件循环内惰性完成索引初始化"""
        async with self._init_lock:
            if not self._ready:
                await self._saver.asetup()
                self._ready = True
                logger.info("Redis checkpoint 索引已初始化")
        return self._saver

    async def aclose(self) -> None:
        """关闭底层 Redis 连接，释放资源"""
        async with self._init_lock:
            if self._ready:
                await self._saver.__aexit__(None, None, None)
                self._ready = False

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        saver = await self._ensure_ready()
        return await saver.aget_tuple(config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        saver = await self._ensure_ready()
        async for item in saver.alist(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        saver = await self._ensure_ready()
        return await saver.aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        saver = await self._ensure_ready()
        await saver.aput_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        saver = await self._ensure_ready()
        await saver.adelete_thread(thread_id)

    def get_next_version(self, current: str | None, channel: None) -> str:
        """生成单调递增的通道版本号，与 AsyncRedisSaver 的格式保持一致"""
        if current is None:
            current_v = 0
        else:
            current_v = int(current.split(".")[0])
        next_v = current_v + 1
        next_h = random.random()
        return f"{next_v:032}.{next_h:016}"


def create_redis_checkpointer(
    url: str = "redis://localhost:6379",
    namespace: str | None = None,
) -> BaseCheckpointSaver:
    """创建 Redis checkpoint saver。

    - 已安装 langgraph-checkpoint-redis 时返回惰性包装的 AsyncRedisSaver
      （真实 Redis 持久化，仅支持异步方法，构造阶段不建立网络连接）。
    - 未安装可选依赖时降级为 InMemorySaver 并输出告警日志。
    """
    if not HAS_REDIS_SAVER:
        logger.warning(
            "未安装 langgraph-checkpoint-redis，Redis checkpoint 降级为内存实现，"
            "进程重启后检查点将丢失；可安装 checkpoint extras 启用真实持久化",
            url=url,
            namespace=namespace,
        )
        return InMemorySaver()

    return LazyAsyncRedisSaver(url, namespace)
