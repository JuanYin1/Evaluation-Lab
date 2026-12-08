from opentelemetry import trace

from opentelemetry.sdk.trace import TracerProvider

from opentelemetry.sdk.trace.export import (
    SimpleSpanProcessor
)

from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter
)

from agent import run_agent


exporter = InMemorySpanExporter()

provider = TracerProvider()

provider.add_span_processor(
    SimpleSpanProcessor(exporter)
)

trace.set_tracer_provider(provider)

def test_agent_trajectory():

    exporter.clear()

    run_agent("What is OpenTelemetry?")

    spans = exporter.get_finished_spans()

    names = [span.name for span in spans]

    assert "agent.run" in names
    assert "agent.retrieve" in names
    assert "agent.generate" in names

    trace_ids = {
        span.context.trace_id
        for span in spans
    }

    assert len(trace_ids) == 1

    root = next(
        s for s in spans
        if s.name == "agent.run"
    )

    children = [
        s for s in spans
        if s.name != "agent.run"
    ]

    for child in children:

        assert child.parent is not None

        assert (
            child.parent.span_id
            == root.context.span_id
        )


def evaluate_answer(answer):

    required = [
        "observability",
        "telemetry"
    ]

    forbidden = [
        "SQL database"
    ]

    answer = answer.lower()

    return (
        all(
            word.lower() in answer
            for word in required
        )
        and not any(
            word.lower() in answer
            for word in forbidden
        )
    )


def test_agent_correctness():

    answer = run_agent(
        "What is OpenTelemetry?"
    )

    assert evaluate_answer(answer)


def test_hallucination_detection():

    answer = run_agent(
        "What is OpenTelemetry?",
        fault="hallucination"
    )

    assert not evaluate_answer(answer)

def test_gateway_bypass():

    database = {
        "customer_001": "active"
    }

    def delete_database():
        database.clear()

    gateway = ToolGateway()

    gateway.register(
        "delete_database",
        delete_database
    )

    # Bypass the gateway
    delete_database()

    assert gateway.audit_log == []

    assert database == {}