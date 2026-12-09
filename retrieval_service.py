import time

from fastapi import FastAPI, Request

from opentelemetry import trace, propagate
from opentelemetry.trace import SpanKind

from telemetry import setup_telemetry
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

app = FastAPI()
FastAPIInstrumentor.instrument_app(app)

# retrieval_service.py

provider = setup_telemetry(
    service_name="retrieval-service"
)

tracer = trace.get_tracer(__name__)



@app.get("/retrieve")
def retrieve(request: Request, query: str):
    print("TRACEPARENT:", request.headers.get("traceparent"))
    with tracer.start_as_current_span(
        "retrieval.search",
        kind=SpanKind.INTERNAL
    ) as span:

        time.sleep(0.1)

        documents = [
            "OpenTelemetry collects telemetry."
        ]

        span.set_attribute(
            "retrieval.result_count",
            len(documents)
        )

        return {
            "documents": documents
        }