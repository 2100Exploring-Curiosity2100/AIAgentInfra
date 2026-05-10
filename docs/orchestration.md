# Orchestration Layer

The Orchestration Layer in Agent Infra provides a framework for creating and managing workflows that coordinate the execution of tasks. It uses LangGraph under the hood to create stateful, directed workflows.

## Overview

The Orchestration Layer is responsible for:
- Defining and managing workflow states
- Creating and compiling workflows
- Executing workflows with proper observability
- Integrating with the Access Layer

## Workflow Types

The Orchestration Layer currently supports three types of workflows:

1. **Simple Linear Workflow**: A straightforward sequence of tasks
2. **Conditional Workflow**: A workflow that branches based on conditions
3. **Loop Workflow**: A workflow that repeats tasks until a condition is met

## Creating Custom Workflows

To create a custom workflow, follow these steps:

### 1. Define a State Model

First, define a state model that inherits from `BaseWorkflowState`:

```python
from pydantic import Field
from agent_infra_orchestration.models import BaseWorkflowState

class MyCustomState(BaseWorkflowState):
    # Add your custom fields here
    input_value: str = Field(..., description="Input value for the workflow")
    output_value: str = Field(default="", description="Output value from the workflow")
    counter: int = Field(default=0, description="A counter for tracking progress")
```

### 2. Define Workflow Nodes

Next, define the nodes that will be part of your workflow. Each node is a function that takes the current state and returns a dictionary of state updates:

```python
from agent_infra_orchestration.observability import trace_function

@trace_function
def process_input(state: MyCustomState) -> dict:
    # Process the input value
    processed_value = state.input_value.upper()
    return {"output_value": processed_value, "counter": state.counter + 1}

@trace_function
def validate_result(state: MyCustomState) -> dict:
    # Validate the result
    if len(state.output_value) > 5:
        return {"metadata": {**state.metadata, "valid": True}}
    else:
        return {"metadata": {**state.metadata, "valid": False}}
```

### 3. Create the Workflow Graph

Create a function that builds and returns the workflow graph:

```python
from langgraph.graph import END, START, StateGraph

def create_my_custom_workflow() -> StateGraph:
    graph = StateGraph(MyCustomState)

    # Add nodes to the graph
    graph.add_node("process_input", process_input)
    graph.add_node("validate_result", validate_result)

    # Define edges between nodes
    graph.add_edge(START, "process_input")
    graph.add_edge("process_input", "validate_result")
    graph.add_edge("validate_result", END)

    return graph
```

### 4. Compile the Workflow

Create a function to compile the workflow and add metrics:

```python
import time
from agent_infra_orchestration.observability import increment_workflow_execution_counter, record_workflow_execution_duration

def compile_my_custom_workflow():
    workflow = create_my_custom_workflow().compile()
    
    # Wrap the workflow to add metrics
    original_invoke = workflow.invoke
    
    def wrapped_invoke(*args, **kwargs):
        workflow_name = "my_custom_workflow"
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
```

## Advanced Workflow Patterns

### Conditional Workflows

For workflows that need to make decisions based on state, use conditional edges:

```python
@trace_function
def conditional_router(state: MyCustomState) -> str:
    if len(state.input_value) > 10:
        return "process_long_input"
    else:
        return "process_short_input"

def create_conditional_workflow() -> StateGraph:
    graph = StateGraph(MyCustomState)

    graph.add_node("process_long_input", process_long_input)
    graph.add_node("process_short_input", process_short_input)

    graph.add_conditional_edges(START, conditional_router)
    graph.add_edge("process_long_input", END)
    graph.add_edge("process_short_input", END)

    return graph
```

### Loop Workflows

For workflows that need to repeat tasks, use a loop router:

```python
@trace_function
def loop_router(state: MyCustomState) -> str:
    if state.counter < 3:
        return "process_input"
    else:
        return END

def create_loop_workflow() -> StateGraph:
    graph = StateGraph(MyCustomState)

    graph.add_node("process_input", process_input)

    graph.add_edge(START, "process_input")
    graph.add_conditional_edges("process_input", loop_router)

    return graph
```

## Using Workflows

To use a workflow in your application:

```python
from agent_infra_orchestration.workflows.my_custom_workflow import compile_my_custom_workflow

# Compile the workflow
workflow = compile_my_custom_workflow()

# Create initial state
initial_state = {
    "workflow_id": "my-workflow-123",
    "input_value": "hello world",
    "messages": [],
    "metadata": {}
}

# Run the workflow
result = workflow.invoke(initial_state)

# Access the result
print(f"Output value: {result['output_value']}")
print(f"Counter: {result['counter']}")
print(f"Valid: {result['metadata'].get('valid')}")
```

## Observability

All workflows automatically include:
- Tracing for each node
- Execution counters
- Execution duration metrics

These metrics can be used to monitor workflow performance and identify bottlenecks.

## Integration with Access Layer

Workflows can be integrated with the Access Layer by implementing a `DownstreamService`:

```python
from typing import Dict, Any
from agent_infra_access.models import Message, MessageRole
from agent_infra_access.routing.engine import DownstreamService
from agent_infra_orchestration.workflows.my_custom_workflow import compile_my_custom_workflow

class MyCustomOrchestrationService(DownstreamService):
    def __init__(self):
        self.workflow = compile_my_custom_workflow()

    async def process_message(
        self,
        message: Message,
        agent_id: str,
        metadata: Dict[str, Any]
    ) -> Message:
        # Convert Access Layer message to workflow state
        workflow_state = {
            "workflow_id": str(message.session_id),
            "input_value": message.content,
            "messages": [
                {
                    "role": message.role.value,
                    "content": message.content,
                    "metadata": message.metadata
                }
            ],
            "metadata": {
                "agent_id": agent_id,
                **metadata
            }
        }

        # Run the workflow
        result = self.workflow.invoke(workflow_state)

        # Convert result back to Access Layer message
        return Message(
            session_id=message.session_id,
            role=MessageRole.ASSISTANT,
            content=result.get("output_value", "No output"),
            metadata={
                "agent_id": agent_id,
                "workflow_id": result.get("workflow_id"),
                **metadata
            }
        )
```

## Best Practices

1. **State Design**: Keep your state models focused on the data needed for your workflow
2. **Node Design**: Make each node focused on a single responsibility
3. **Error Handling**: Include error handling in your nodes
4. **Testing**: Write tests for your workflows
5. **Observability**: Use the built-in tracing and metrics for monitoring

## Example Workflows

### Simple Linear Workflow

```python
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
```

### Conditional Workflow

```python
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
```

### Loop Workflow

```python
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
```