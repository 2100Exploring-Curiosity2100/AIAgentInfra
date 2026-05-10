from langgraph.graph import END, START, StateGraph
from pydantic import Field
import time

from agent_infra_orchestration.models import BaseWorkflowState
from agent_infra_orchestration.observability import trace_function, increment_workflow_execution_counter, record_workflow_execution_duration


class SimpleLinearState(BaseWorkflowState):
    count: int = Field(default=0, description="Counter that gets incremented")


@trace_function
def increment_count_1(state: SimpleLinearState) -> dict:
    return {"count": state.count + 1}


@trace_function
def increment_count_2(state: SimpleLinearState) -> dict:
    return {"count": state.count + 1}


@trace_function
def increment_count_3(state: SimpleLinearState) -> dict:
    return {"count": state.count + 1}


def create_simple_linear_workflow() -> StateGraph:
    graph = StateGraph(SimpleLinearState)

    graph.add_node("increment_count_1", increment_count_1)
    graph.add_node("increment_count_2", increment_count_2)
    graph.add_node("increment_count_3", increment_count_3)

    graph.add_edge(START, "increment_count_1")
    graph.add_edge("increment_count_1", "increment_count_2")
    graph.add_edge("increment_count_2", "increment_count_3")
    graph.add_edge("increment_count_3", END)

    return graph


def compile_simple_linear_workflow():
    workflow = create_simple_linear_workflow().compile()
    
    # Wrap the workflow to add metrics
    original_invoke = workflow.invoke
    
    def wrapped_invoke(*args, **kwargs):
        workflow_name = "simple_linear"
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
