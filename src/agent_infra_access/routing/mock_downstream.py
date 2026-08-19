from typing import Any

# Use the real OrchestrationService instead of mock
from agent_infra_orchestration.access_integration import OrchestrationService

from ..models import Message
from .engine import DownstreamService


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
