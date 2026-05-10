import uuid

from agent_infra_orchestration.workflows.conditional import (
    ConditionalState,
    compile_conditional_workflow,
)


def test_conditional_workflow_even():
    workflow = compile_conditional_workflow()
    initial_state = ConditionalState(workflow_id=str(uuid.uuid4()), input_number=4)
    result = workflow.invoke(initial_state.model_dump())
    assert result["result"] == "even"


def test_conditional_workflow_odd():
    workflow = compile_conditional_workflow()
    initial_state = ConditionalState(workflow_id=str(uuid.uuid4()), input_number=5)
    result = workflow.invoke(initial_state.model_dump())
    assert result["result"] == "odd"
