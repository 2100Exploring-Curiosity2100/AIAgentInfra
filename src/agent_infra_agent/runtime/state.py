"""Agent 状态快照存储

提供 AgentStateStore 抽象基类、内存实现与可选 Redis 实现（redis 未安装时
自动降级），用于 Agent 状态的快照与恢复。模式参考 agent_infra_access/session/store.py。
"""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)

try:
    import redis.asyncio as aioredis

    REDIS_AVAILABLE = True
except ImportError:  # pragma: no cover - 环境未安装 redis 时降级
    aioredis = None  # type: ignore[assignment]
    REDIS_AVAILABLE = False


class AgentStateSnapshot(BaseModel):
    """Agent 状态快照模型"""

    agent_id: str = Field(description="Agent 唯一标识")
    status: str = Field(default="idle", description="快照时的 Agent 状态")
    state: dict[str, Any] = Field(default_factory=dict, description="Agent 状态数据")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="快照创建时间"
    )


class AgentStateStore(ABC):
    """Agent 状态存储抽象基类"""

    @abstractmethod
    async def save(self, snapshot: AgentStateSnapshot) -> None:
        """保存状态快照"""
        ...

    @abstractmethod
    async def load(self, agent_id: str) -> AgentStateSnapshot | None:
        """加载指定 Agent 的最新状态快照"""
        ...

    @abstractmethod
    async def delete(self, agent_id: str) -> None:
        """删除指定 Agent 的状态快照"""
        ...

    @abstractmethod
    async def exists(self, agent_id: str) -> bool:
        """判断指定 Agent 是否存在状态快照"""
        ...


class InMemoryAgentStateStore(AgentStateStore):
    """内存实现的 Agent 状态存储"""

    def __init__(self) -> None:
        self._snapshots: dict[str, AgentStateSnapshot] = {}

    async def save(self, snapshot: AgentStateSnapshot) -> None:
        """保存状态快照到内存"""
        self._snapshots[snapshot.agent_id] = snapshot
        logger.info("保存状态快照", agent_id=snapshot.agent_id, status=snapshot.status)

    async def load(self, agent_id: str) -> AgentStateSnapshot | None:
        """从内存加载状态快照"""
        return self._snapshots.get(agent_id)

    async def delete(self, agent_id: str) -> None:
        """从内存删除状态快照"""
        if agent_id in self._snapshots:
            del self._snapshots[agent_id]

    async def exists(self, agent_id: str) -> bool:
        """判断内存中是否存在状态快照"""
        return agent_id in self._snapshots


class RedisAgentStateStore(AgentStateStore):
    """Redis 实现的 Agent 状态存储

    接受外部注入的 redis 异步客户端；redis 未安装且未注入客户端时抛出运行时错误。
    """

    def __init__(
        self,
        redis_client: Any | None = None,
        redis_url: str = "redis://localhost:6379/0",
        key_prefix: str = "agent_state:",
        ttl: int | None = None,
    ) -> None:
        if redis_client is not None:
            self._redis = redis_client
        elif REDIS_AVAILABLE:
            self._redis = aioredis.from_url(redis_url)
        else:
            raise RuntimeError("redis 未安装且未注入客户端，无法创建 RedisAgentStateStore")
        self._key_prefix = key_prefix
        self._ttl = ttl

    def _key(self, agent_id: str) -> str:
        """构造 Redis 键名"""
        return f"{self._key_prefix}{agent_id}"

    async def save(self, snapshot: AgentStateSnapshot) -> None:
        """保存状态快照到 Redis"""
        data = snapshot.model_dump_json()
        if self._ttl:
            await self._redis.setex(self._key(snapshot.agent_id), self._ttl, data)
        else:
            await self._redis.set(self._key(snapshot.agent_id), data)
        logger.info("保存状态快照到Redis", agent_id=snapshot.agent_id)

    async def load(self, agent_id: str) -> AgentStateSnapshot | None:
        """从 Redis 加载状态快照"""
        data = await self._redis.get(self._key(agent_id))
        if not data:
            return None
        return AgentStateSnapshot.model_validate_json(data)

    async def delete(self, agent_id: str) -> None:
        """从 Redis 删除状态快照"""
        await self._redis.delete(self._key(agent_id))

    async def exists(self, agent_id: str) -> bool:
        """判断 Redis 中是否存在状态快照"""
        count = await self._redis.exists(self._key(agent_id))
        return bool(count > 0)


def create_agent_state_store(
    backend: str = "memory",
    redis_client: Any | None = None,
    redis_url: str = "redis://localhost:6379/0",
    ttl: int | None = None,
) -> AgentStateStore:
    """状态存储工厂函数

    backend 为 "redis" 但 redis 不可用且未注入客户端时，自动降级为内存实现。
    """
    if backend == "redis":
        if redis_client is not None or REDIS_AVAILABLE:
            return RedisAgentStateStore(
                redis_client=redis_client, redis_url=redis_url, ttl=ttl
            )
        logger.warning("redis 不可用，状态存储降级为内存实现")
        return InMemoryAgentStateStore()
    return InMemoryAgentStateStore()
