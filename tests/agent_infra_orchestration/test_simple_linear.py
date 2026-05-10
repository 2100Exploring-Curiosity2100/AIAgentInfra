import uuid

from agent_infra_orchestration.workflows.simple_linear import (
    SimpleLinearState,
    compile_simple_linear_workflow,
)


def test_simple_linear_workflow():
    workflow = compile_simple_linear_workflow()
    initial_state = SimpleLinearState(workflow_id=str(uuid.uuid4()))
    result = workflow.invoke(initial_state.model_dump())
    assert result["count"] == 3


def test_simple_linear_workflow_custom_initial_count():
    workflow = compile_simple_linear_workflow()
    initial_state = SimpleLinearState(workflow_id=str(uuid.uuid4()), count=5)
    result = workflow.invoke(initial_state.model_dump())
    assert result["count"] == 8
