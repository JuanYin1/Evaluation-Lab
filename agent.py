import time
import uuid

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from telemetry import setup_telemetry


tracer = trace.get_tracer(__name__)


def retrieve(query, fault=None):

    with tracer.start_as_current_span(
        "agent.retrieve"
    ) as span:

        span.set_attribute(
            "retrieval.top_k", 3
        )

        time.sleep(0.1)

        if fault == "retrieval":
            raise TimeoutError(
                "Vector database timeout"
            )

        documents = [
            "OpenTelemetry collects telemetry.",
            "A trace contains related spans.",
            "A span represents an operation."
        ]

        span.set_attribute(
            "retrieval.result_count",
            len(documents)
        )

        return documents


def generate(documents, fault=None):

    with tracer.start_as_current_span(
        "agent.generate"
    ) as span:

        span.set_attribute(
            "agent.model", "mock-llm"
        )

        time.sleep(0.2)

        if fault == "hallucination":
            return "OpenTelemetry is a SQL database."

        return (
            "OpenTelemetry is an observability "
            "framework for collecting telemetry."
        )


def run_agent(query, fault=None):

    with tracer.start_as_current_span(
        "agent.run"
    ) as span:
        span.set_attribute(
            "agent.run_id", str(uuid.uuid4())
        )

        try:
            documents = retrieve(query, fault)

            answer = generate(documents, fault)

            span.set_attribute(
                "agent.execution_completed", True
            )

            return answer

        except Exception as exc:

            span.set_attribute(
                "agent.execution_completed", False
            )

            span.set_attribute(
                "error.type", type(exc).__name__
            )

            span.set_status(Status(StatusCode.ERROR))

            raise


if __name__ == "__main__":

    provider = setup_telemetry()

    try:
        result = run_agent(
            "What is OpenTelemetry?",
        )

        print("ANSWER:", result)

    finally:
        provider.shutdown()