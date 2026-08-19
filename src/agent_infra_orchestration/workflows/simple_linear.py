import time

from langgraph.graph import END, START, StateGraph
from pydantic import Field

from agent_infra_orchestration.models import BaseWorkflowState
from agent_infra_orchestration.observability import (
    increment_workflow_execution_counter,
    record_workflow_execution_duration,
    trace_function,
)
from agent_infra_orchestration.workflows.node_guard import node_guard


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

    # 节点级容错（对齐 LangGraph v1.2 每节点 timeout= / error_handler=）
    # 当前环境 langgraph==1.1.8，采用版本无关的 node_guard 包装层实现等价能力。
    graph.add_node(
        "increment_count_1",
        node_guard(increment_count_1, timeout=30.0, node_name="increment_count_1"),
    )
    graph.add_node(
        "increment_count_2",
        node_guard(increment_count_2, timeout=30.0, node_name="increment_count_2"),
    )
    graph.add_node(
        "increment_count_3",
        node_guard(increment_count_3, timeout=30.0, node_name="increment_count_3"),
    )

    graph.add_edge(START, "increment_count_1")
    graph.add_edge("increment_count_1", "increment_count_2")
    graph.add_edge("increment_count_2", "increment_count_3")
    graph.add_edge("increment_count_3", END)

    return graph


def compile_simple_linear_workflow():
    workflow = create_simple_linear_workflow().compile()

    # Wrap the workflow to add metrics（同步与异步路径均覆盖）
    original_invoke = workflow.invoke
    original_ainvoke = workflow.ainvoke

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

    async def wrapped_ainvoke(*args, **kwargs):
        workflow_name = "simple_linear"
        start_time = time.time()

        increment_workflow_execution_counter(workflow_name)

        try:
            result = await original_ainvoke(*args, **kwargs)
            return result
        finally:
            duration_ms = (time.time() - start_time) * 1000
            record_workflow_execution_duration(workflow_name, duration_ms)

    workflow.invoke = wrapped_invoke
    workflow.ainvoke = wrapped_ainvoke
    return workflow
