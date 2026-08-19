from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class BaseWorkflowState(BaseModel):
    """Base state model for all LangGraph workflows"""
    workflow_id: str = Field(..., description="Unique ID for the workflow instance")
    messages: list[dict[str, Any]] = Field(
        default_factory=list, description="List of messages in the workflow"
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the workflow was created",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the workflow was last updated",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Additional metadata for the workflow"
    )
