import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

# Set up tracing provider
resource = Resource(attributes={
    "service.name": "agent-infra-orchestration",
    "service.version": "0.1.0"
})

provider = TracerProvider(resource=resource)

# Set up OTLP exporter
otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/v1/traces")
exporter = OTLPSpanExporter(endpoint=otlp_endpoint)

# Add batch span processor
processor = BatchSpanProcessor(exporter)
provider.add_span_processor(processor)

# Set as global tracer provider
trace.set_tracer_provider(provider)

# Get tracer
tracer = trace.get_tracer(__name__)


def get_tracer():
    """Get the global tracer instance."""
    return tracer


def trace_function(func):
    """Decorator to trace a function."""
    def wrapper(*args, **kwargs):
        with tracer.start_as_current_span(func.__name__):
            return func(*args, **kwargs)
    return wrapper
