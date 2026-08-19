import asyncio
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import structlog
from pydantic import BaseModel

logger = structlog.get_logger(__name__)


class BusMessage(BaseModel):
    """总线消息模型"""
    id: str = ""
    session_id: str = ""
    content: Any = None
    metadata: dict[str, Any] = {}
    priority: int = 0
    created_at: str = ""

    def __init__(self, **data):
        super().__init__(**data)
        if not self.id:
            self.id = str(uuid.uuid4())
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat()


class SessionMessageQueue:
    """会话消息队列

    支持异步消息消费和非阻塞 peek
    """

    def __init__(self, session_id: str, max_size: int = 1000):
        self._session_id = session_id
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=max_size)
        self._peek_cache: BusMessage | None = None
        self._logger = logger.bind(component="SessionMessageQueue", session_id=session_id)

    async def put(self, message: BusMessage) -> None:
        """放入消息"""
        await self._queue.put(message)
        self._peek_cache = message
        self._logger.debug("消息已入队", message_id=message.id)

    async def get(self) -> BusMessage:
        """获取消息（阻塞）"""
        message = await self._queue.get()
        if self._peek_cache and self._peek_cache.id == message.id:
            self._peek_cache = None
        self._logger.debug("消息已出队", message_id=message.id)
        return message

    async def peek(self) -> BusMessage | None:
        """非阻塞查看下一条消息"""
        if self._peek_cache:
            return self._peek_cache
        try:
            message = self._queue.get_nowait()
            self._peek_cache = message
            await self._queue.put(message)
            return message
        except asyncio.QueueEmpty:
            return None

    def qsize(self) -> int:
        """获取队列大小"""
        return self._queue.qsize()

    def empty(self) -> bool:
        """队列是否为空"""
        return self._queue.empty()


class MessageBus:
    """异步消息总线

    支持多会话的消息路由，提供异步消息传递和非阻塞 peek
    """

    def __init__(self, max_queue_size: int = 1000):
        self._queues: dict[str, SessionMessageQueue] = {}
        self._max_queue_size = max_queue_size
        self._lock = asyncio.Lock()
        self._subscribers: dict[str, asyncio.Queue] = defaultdict(asyncio.Queue)
        self._logger = logger.bind(component="MessageBus")

    async def get_or_create_queue(self, session_id: str) -> SessionMessageQueue:
        """获取或创建会话消息队列（快路径无锁，仅首建时加锁 + setdefault 原子写入）"""
        queue = self._queues.get(session_id)
        if queue is not None:
            return queue
        async with self._lock:
            return self._queues.setdefault(
                session_id,
                SessionMessageQueue(
                    session_id=session_id,
                    max_size=self._max_queue_size,
                ),
            )

    async def publish(
        self,
        session_id: str,
        content: Any,
        metadata: dict[str, Any] | None = None,
        priority: int = 0,
    ) -> BusMessage:
        """发布消息到指定会话"""
        queue = await self.get_or_create_queue(session_id)

        message = BusMessage(
            session_id=session_id,
            content=content,
            metadata=metadata or {},
            priority=priority,
        )

        await queue.put(message)

        if session_id in self._subscribers:
            await self._subscribers[session_id].put(message)

        self._logger.debug("消息已发布", session_id=session_id, message_id=message.id)
        return message

    async def subscribe(self, session_id: str) -> BusMessage:
        """订阅会话消息"""
        queue = await self.get_or_create_queue(session_id)
        message = await queue.get()
        self._logger.debug("消息已订阅", session_id=session_id, message_id=message.id)
        return message

    async def peek(self, session_id: str) -> BusMessage | None:
        """非阻塞查看会话消息"""
        if session_id not in self._queues:
            return None
        return await self._queues[session_id].peek()

    def get_active_sessions(self) -> list[str]:
        """获取所有活跃会话"""
        return list(self._queues.keys())

    async def remove_session(self, session_id: str) -> None:
        """移除会话队列"""
        if session_id in self._queues:
            del self._queues[session_id]
        if session_id in self._subscribers:
            del self._subscribers[session_id]

    def clear_all(self) -> None:
        """清除所有会话"""
        self._queues.clear()
        self._subscribers.clear()
