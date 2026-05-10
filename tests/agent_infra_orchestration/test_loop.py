import uuid

from agent_infra_orchestration.workflows.loop import (
    LoopState,
    compile_loop_workflow,
)


def test_loop_workflow():
    workflow = compile_loop_workflow()
    initial_state = LoopState(workflow_id=str(uuid.uuid4()))
    result = workflow.invoke(initial_state.model_dump())
    assert result["count"] == 5


def test_loop_workflow_custom_initial_count():
    workflow = compile_loop_workflow()
    initial_state = LoopState(workflow_id=str(uuid.uuid4()), count=3)
    result = workflow.invoke(initial_state.model_dump())
    assert result["count"] == 5
