import sys

import httpx


JAEGER_URL = "http://localhost:16686"


def get_trace(trace_id):

    response = httpx.get(
        f"{JAEGER_URL}/api/traces/{trace_id}",
        timeout=10,
    )

    response.raise_for_status()

    traces = response.json()["data"]

    if not traces:
        raise LookupError("Trace not found")

    return traces[0]


def summarize_trace(trace):

    for span in trace["spans"]:

        process_id = span["processID"]

        service = trace["processes"][
            process_id
        ]["serviceName"]

        print({
            "service": service,
            "operation": span["operationName"],
            "span_id": span["spanID"],
            "duration_ms": span["duration"] / 1000,
            "references": span["references"],
        })

def evaluate_trajectory(trace):

    expected_operations = {
        "agent.run",
        "retrieval.client",
        "retrieval.server",
    }

    observed_operations = {
        span["operationName"]
        for span in trace["spans"]
    }

    missing = (
        expected_operations
        - observed_operations
    )

    return {
        "verdict": (
            "INCONCLUSIVE"
            if missing
            else "PASS"
        ),
        "expected": sorted(expected_operations),
        "observed": sorted(observed_operations),
        "missing": sorted(missing),
    }


if __name__ == "__main__":

    trace_id = sys.argv[1]

    trace = get_trace(trace_id)

    summarize_trace(trace)
    print(evaluate_trajectory(trace))