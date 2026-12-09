import httpx

from opentelemetry import trace, propagate
from opentelemetry.trace import SpanKind

from telemetry import setup_telemetry
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor


HTTPXClientInstrumentor().instrument()

provider = setup_telemetry(
    service_name="agent-service"
)

tracer = trace.get_tracer(__name__)


def retrieve(query):

    with tracer.start_as_current_span(
        "retrieval.client",
        kind=SpanKind.CLIENT
    ):

        response = httpx.get(
            "http://localhost:8001/retrieve",
            params={"query": query},
            timeout=5.0
        )

        response.raise_for_status()

        return response.json()


def run():

    with tracer.start_as_current_span(
        "agent.run"
    ):

        return retrieve(
            "What is OpenTelemetry?"
        )


if __name__ == "__main__":

    try:
        print(run())

    finally:
        provider.shutdown()