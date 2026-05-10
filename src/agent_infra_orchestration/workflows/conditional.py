from langgraph.graph import END, START, StateGraph
from pydantic import Field
import time

from agent_infra_orchestration.models import BaseWorkflowState
from agent_infra_orchestration.observability import trace_function, increment_workflow_execution_counter, record_workflow_execution_duration


class ConditionalState(BaseWorkflowState):
    input_number: int = Field(..., description="Input number to check for even/odd")
    result: str = Field(default="", description="Result of the conditional check")


@trace_function
def even_handler(state: ConditionalState) -> dict:
    return {"result": "even"}


@trace_function
def odd_handler(state: ConditionalState) -> dict:
    return {"result": "odd"}


@trace_function
def conditional_router(state: ConditionalState) -> str:
    if state.input_number % 2 == 0:
        return "even_handler"
    else:
        return "odd_handler"


def create_conditional_workflow() -> StateGraph:
    graph = StateGraph(ConditionalState)

    graph.add_node("even_handler", even_handler)
    graph.add_node("odd_handler", odd_handler)

    graph.add_conditional_edges(START, conditional_router)
    graph.add_edge("even_handler", END)
    graph.add_edge("odd_handler", END)

    return graph


def compile_conditional_workflow():
    workflow = create_conditional_workflow().compile()
    
    # Wrap the workflow to add metrics
    original_invoke = workflow.invoke
    
    def wrapped_invoke(*args, **kwargs):
        workflow_name = "conditional"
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
