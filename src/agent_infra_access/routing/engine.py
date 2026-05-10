from abc import ABC, abstractmethod
from typing import Any
from uuid import UUID

from .router import BaseRouter, RoutingDecision
from ..converters.registry import get_converter
from ..models import Message, User, ChannelType, MessageRole, Session
from ..session.manager import SessionManager
from ..session.message_store import MessageStore


class DownstreamService(ABC):
    @abstractmethod
    async def process_message(
        self,
        message: Message,
        agent_id: str,
        metadata: dict[str, Any]
    ) -> Message:
        pass


class RoutingEngine:
    def __init__(
        self,
        router: BaseRouter,
        downstream: DownstreamService,
        session_manager: SessionManager,
        message_store: MessageStore
    ):
        self.router = router
        self.downstream = downstream
        self.session_manager = session_manager
        self.message_store = message_store

    async def process_channel_message(
        self,
        channel_type: ChannelType,
        channel_message: Any,
        user: User,
        session_id: UUID | None = None,
        channel_id: str | None = None
    ) -> tuple[Any, Session]:
        converter = get_converter(channel_type)

        if session_id:
            session = await self.session_manager.get_session(session_id)
            if not session:
                session = await self.session_manager.create_session(
                    user=user,
                    channel_type=channel_type,
                    channel_id=channel_id
                )
        else:
            session = await self.session_manager.create_session(
                user=user,
                channel_type=channel_type,
                channel_id=channel_id
            )

        internal_message = converter.to_internal(channel_message, user, session.id)
        await self.message_store.add(internal_message)

        routing_decision = await self.router.route(
            message=internal_message,
            user=user,
            channel_type=channel_type,
            channel_id=channel_id
        )

        response_message = await self.downstream.process_message(
            message=internal_message,
            agent_id=routing_decision.agent_id,
            metadata=routing_decision.metadata
        )
        await self.message_store.add(response_message)

        await self.session_manager.update_session(session)

        channel_response = converter.from_internal(response_message)

        return channel_response, session
