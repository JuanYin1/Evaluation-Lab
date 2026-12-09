import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from opentelemetry.sdk.trace.sampling import (
    ALWAYS_ON,
    ParentBased,
)

from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    ConsoleSpanExporter,
)

from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
    OTLPSpanExporter,
)


def setup_telemetry(
    service_name="research-agent",
    console=True,
    remote=True,
):

    resource = Resource.create({
        "service.name": service_name,
        "service.version": "0.1.0",
        "deployment.environment.name": "local",
    })

    provider = TracerProvider(
        resource=resource,
        sampler=ParentBased(root=ALWAYS_ON),
    )

    if console:
        provider.add_span_processor(
            SimpleSpanProcessor(
                ConsoleSpanExporter()
            )
        )

    if remote:
        endpoint = os.getenv(
            "OTEL_EXPORTER_OTLP_ENDPOINT",
            "http://localhost:4317",
        )

        exporter = OTLPSpanExporter(
            endpoint=endpoint,
            insecure=True,
            timeout=5,
        )

        processor = BatchSpanProcessor(
            exporter,
            max_queue_size=2048,
            max_export_batch_size=512,
            schedule_delay_millis=1000,
        )

        provider.add_span_processor(processor)

    trace.set_tracer_provider(provider)

    return provider