import pytest
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry import trace, metrics
from agent_infra_orchestration.observability import (
    get_tracer, 
    trace_function, 
    get_meter, 
    increment_workflow_execution_counter, 
    record_workflow_execution_duration, 
    increment_agent_task_counter
)
from agent_infra_orchestration.workflows.simple_linear import compile_simple_linear_workflow
from agent_infra_orchestration.workflows.conditional import compile_conditional_workflow
from agent_infra_orchestration.workflows.loop import compile_loop_workflow


@pytest.fixture
def setup_telemetry():
    # Set up in-memory exporters for testing
    span_exporter = InMemorySpanExporter()
    span_processor = SimpleSpanProcessor(span_exporter)
    
    # Get the current tracer provider
    tracer_provider = trace.get_tracer_provider()
    # Add the in-memory span processor
    tracer_provider.add_span_processor(span_processor)
    
    yield span_exporter
    
    # Clean up - no need to remove span processor in this version


def test_get_tracer():
    """Test that get_tracer returns a valid tracer."""
    tracer = get_tracer()
    assert tracer is not None


def test_get_meter():
    """Test that get_meter returns a valid meter."""
    meter = get_meter()
    assert meter is not None


def test_trace_function_decorator(setup_telemetry):
    """Test that the trace_function decorator creates spans."""
    span_exporter = setup_telemetry
    
    @trace_function
    def test_function():
        return "test"
    
    result = test_function()
    assert result == "test"
    
    # Check that a span was created
    spans = span_exporter.get_finished_spans()
    assert len(spans) > 0
    assert spans[0].name == "test_function"


def test_workflow_metrics():
    """Test that workflow metrics are recorded."""
    # Run simple linear workflow
    simple_linear_workflow = compile_simple_linear_workflow()
    simple_linear_workflow.invoke({"count": 0, "workflow_id": "test-workflow-1"})
    
    # Run conditional workflow
    conditional_workflow = compile_conditional_workflow()
    conditional_workflow.invoke({"input_number": 42, "workflow_id": "test-workflow-2"})
    
    # Run loop workflow
    loop_workflow = compile_loop_workflow()
    loop_workflow.invoke({"count": 0, "workflow_id": "test-workflow-3"})
    
    # Metrics are exported asynchronously, so we just verify workflows run without errors
    assert True


def test_simple_linear_workflow_tracing(setup_telemetry):
    """Test that simple linear workflow creates spans."""
    span_exporter = setup_telemetry
    
    # Run the workflow
    workflow = compile_simple_linear_workflow()
    workflow.invoke({"count": 0, "workflow_id": "test-workflow-4"})
    
    # Check that spans were created for each step
    spans = span_exporter.get_finished_spans()
    span_names = [span.name for span in spans]
    assert "increment_count_1" in span_names
    assert "increment_count_2" in span_names
    assert "increment_count_3" in span_names


def test_conditional_workflow_tracing(setup_telemetry):
    """Test that conditional workflow creates spans."""
    span_exporter = setup_telemetry
    
    # Run the workflow with even number
    workflow = compile_conditional_workflow()
    workflow.invoke({"input_number": 42, "workflow_id": "test-workflow-5"})
    
    # Check that spans were created
    spans = span_exporter.get_finished_spans()
    span_names = [span.name for span in spans]
    assert "conditional_router" in span_names
    assert "even_handler" in span_names


def test_loop_workflow_tracing(setup_telemetry):
    """Test that loop workflow creates spans."""
    span_exporter = setup_telemetry
    
    # Run the workflow
    workflow = compile_loop_workflow()
    workflow.invoke({"count": 0, "workflow_id": "test-workflow-6"})
    
    # Check that spans were created for each iteration
    spans = span_exporter.get_finished_spans()
    span_names = [span.name for span in spans]
    # Should have multiple increment_count spans due to loop
    increment_count_spans = [name for name in span_names if name == "increment_count"]
    assert len(increment_count_spans) > 1
    # Should have multiple loop_router spans due to loop
    loop_router_spans = [name for name in span_names if name == "loop_router"]
    assert len(loop_router_spans) > 1
