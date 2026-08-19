"""Agent 间通信协议模块

定义多 Agent 协作的唯一消息契约：消息类型枚举、消息模型与幂等信封。
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class MessageType(str, Enum):
    """Agent 间消息类型"""

    TASK_ASSIGN = "task_assign"
    TASK_RESULT = "task_result"
    STATE_SYNC = "state_sync"
    CONFLICT_RESOLVE = "conflict_resolve"
    HEARTBEAT = "heartbeat"
    ACK = "ack"
    NACK = "nack"


class AgentMessage(BaseModel):
    """Agent 间通信消息"""

    message_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()), description="消息唯一标识"
    )
    sender_id: str = Field(..., description="发送方 Agent ID")
    receiver_ids: list[str] = Field(default_factory=list, description="接收方 Agent ID 列表")
    message_type: MessageType = Field(..., description="消息类型")
    payload: dict[str, Any] = Field(default_factory=dict, description="消息负载")
    correlation_id: str | None = Field(default=None, description="关联 ID，用于串联同一会话的消息")
    trace_id: str | None = Field(default=None, description="分布式追踪 ID")
    priority: int = Field(default=0, description="消息优先级，数值越大优先级越高")
    ttl_seconds: float | None = Field(
        default=None, description="消息存活时间（秒），None 表示不过期"
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="消息创建时间（UTC）"
    )

    def is_expired(self, now: datetime | None = None) -> bool:
        """判断消息是否已超过 TTL"""
        if self.ttl_seconds is None:
            return False
        current = now if now is not None else datetime.now(timezone.utc)
        return (current - self.created_at).total_seconds() > self.ttl_seconds


class AgentEnvelope(BaseModel):
    """消息信封：包裹 AgentMessage 并携带幂等键"""

    message: AgentMessage = Field(..., description="被包裹的 Agent 消息")
    idempotency_key: str = Field(
        default_factory=lambda: str(uuid.uuid4()), description="幂等键，用于消息去重"
    )

    @property
    def dedup_key(self) -> str:
        """去重键：correlation_id（缺省回退 message_id）与幂等键的组合"""
        correlation = self.message.correlation_id or self.message.message_id
        return f"{correlation}:{self.idempotency_key}"
