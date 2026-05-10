from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
import os

# Set up metrics provider
resource = Resource(attributes={
    "service.name": "agent-infra-orchestration",
    "service.version": "0.1.0"
})

# Set up OTLP exporter
otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/v1/metrics")
exporter = OTLPMetricExporter(endpoint=otlp_endpoint)

# Create metric reader
reader = PeriodicExportingMetricReader(exporter, export_interval_millis=10000)

# Create meter provider
provider = MeterProvider(resource=resource, metric_readers=[reader])

# Set as global meter provider
metrics.set_meter_provider(provider)

# Get meter
meter = metrics.get_meter(__name__)

# Define common metrics
workflow_execution_counter = meter.create_counter(
    "workflow.executions",
    description="Number of workflow executions",
    unit="1"
)

workflow_execution_duration = meter.create_histogram(
    "workflow.execution.duration",
    description="Duration of workflow executions",
    unit="ms"
)

agent_task_counter = meter.create_counter(
    "agent.tasks",
    description="Number of agent tasks executed",
    unit="1"
)


def get_meter():
    """Get the global meter instance."""
    return meter


def increment_workflow_execution_counter(workflow_name: str):
    """Increment the workflow execution counter."""
    workflow_execution_counter.add(1, {"workflow.name": workflow_name})


def record_workflow_execution_duration(workflow_name: str, duration_ms: float):
    """Record workflow execution duration."""
    workflow_execution_duration.record(duration_ms, {"workflow.name": workflow_name})


def increment_agent_task_counter(task_name: str):
    """Increment the agent task counter."""
    agent_task_counter.add(1, {"task.name": task_name})
