import uuid

from opentelemetry import trace, propagate
from opentelemetry.context import Context
from opentelemetry.trace import Link

from telemetry import setup_telemetry

tracer = trace.get_tracer(__name__)


def submit_task(run_id):

    with tracer.start_as_current_span(
        "agent.submit"
    ) as span:

        span.set_attribute(
            "agent.run_id", run_id
        )

        carrier = {}
        propagate.inject(carrier)

        # 模拟写入 Queue 或 Durable Checkpoint
        message = {
            "run_id": run_id,
            "trace_context": carrier,
            "task": "research"
        }

        return message


def resume_task(message):

    previous_context = propagate.extract(
        message["trace_context"]
    )

    previous_span = trace.get_current_span(
        previous_context
    )

    previous_span_context = (
        previous_span.get_span_context()
    )

    links = []

    if previous_span_context.is_valid:
        links.append(
            Link(previous_span_context)
        )

    with tracer.start_as_current_span(
        "agent.resume",
        context=Context(),
        links=links
    ) as span:

        span.set_attribute(
            "agent.run_id",
            message["run_id"]
        )

        print("Resuming task...")


if __name__ == "__main__":

    provider = setup_telemetry()

    try:
        run_id = str(uuid.uuid4())

        message = submit_task(run_id)

        resume_task(message)

    finally:
        provider.shutdown()