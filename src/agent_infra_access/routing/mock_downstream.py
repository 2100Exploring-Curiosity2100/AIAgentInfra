from typing import Any

from .engine import DownstreamService
from ..models import Message, MessageRole

# Use the real OrchestrationService instead of mock
from agent_infra_orchestration.access_integration import OrchestrationService


class MockDownstreamService(DownstreamService):
    def __init__(self):
        # Use the real OrchestrationService
        self.orchestration_service = OrchestrationService()

    async def process_message(
        self,
        message: Message,
        agent_id: str,
        metadata: dict[str, Any]
    ) -> Message:
        # Delegate to the real OrchestrationService
        return await self.orchestration_service.process_message(
            message=message,
            agent_id=agent_id,
            metadata=metadata
        )
