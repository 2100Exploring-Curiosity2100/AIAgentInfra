from langgraph.graph import END, START, StateGraph
from pydantic import Field
import time

from agent_infra_orchestration.models import BaseWorkflowState
from agent_infra_orchestration.observability import trace_function, increment_workflow_execution_counter, record_workflow_execution_duration


class LoopState(BaseWorkflowState):
    count: int = Field(default=0, description="Counter that increments until 5")


@trace_function
def increment_count(state: LoopState) -> dict:
    return {"count": state.count + 1}


@trace_function
def loop_router(state: LoopState) -> str:
    if state.count < 5:
        return "increment_count"
    else:
        return END


def create_loop_workflow() -> StateGraph:
    graph = StateGraph(LoopState)

    graph.add_node("increment_count", increment_count)

    graph.add_edge(START, "increment_count")
    graph.add_conditional_edges("increment_count", loop_router)

    return graph


def compile_loop_workflow():
    workflow = create_loop_workflow().compile()
    
    # Wrap the workflow to add metrics
    original_invoke = workflow.invoke
    
    def wrapped_invoke(*args, **kwargs):
        workflow_name = "loop"
        start_time = time.time()
        
        # Increment execution counter
        increment_workflow_execution_counter(workflow_name)
        
        try:
            result = original_invoke(*args, **kwargs)
            return result
        finally:
            # Record execution duration
            duration_ms = (time.time() - start_time) * 1000
            record_workflow_execution_duration(workflow_name, duration_ms)
    
    workflow.invoke = wrapped_invoke
    return workflow
