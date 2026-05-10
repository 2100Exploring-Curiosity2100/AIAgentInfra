from abc import ABC, abstractmethod
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from ..models import Message, User, ChannelType


class RoutingDecision(BaseModel):
    agent_id: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class BaseRouter(ABC):
    @abstractmethod
    async def route(
        self,
        message: Message,
        user: User,
        channel_type: ChannelType,
        channel_id: str | None = None
    ) -> RoutingDecision:
        pass
