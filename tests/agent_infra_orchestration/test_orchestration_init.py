import pytest
from agent_infra_orchestration.models import BaseWorkflowState
from datetime import datetime
import uuid


def test_base_workflow_state_creation():
    """Test that BaseWorkflowState can be created successfully"""
    workflow_id = str(uuid.uuid4())
    state = BaseWorkflowState(workflow_id=workflow_id)
    assert state.workflow_id == workflow_id
    assert state.messages == []
    assert isinstance(state.created_at, datetime)
    assert isinstance(state.updated_at, datetime)
    assert state.metadata == {}


def test_base_workflow_state_with_messages():
    """Test BaseWorkflowState with initial messages"""
    workflow_id = str(uuid.uuid4())
    messages = [{"role": "user", "content": "Hello"}]
    state = BaseWorkflowState(
        workflow_id=workflow_id,
        messages=messages,
        metadata={"key": "value"}
    )
    assert state.messages == messages
    assert state.metadata == {"key": "value"}


def test_langgraph_import():
    """Test that LangGraph can be imported successfully"""
    from langgraph.graph import StateGraph, START, END
    # If we get here without errors, the import worked
    assert True
