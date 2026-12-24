import json
import time
import uuid

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
    start_http_server,
)


# --------------------------------------------------
# Application metrics
# --------------------------------------------------

RUNS_STARTED = Counter(
    "agent_runs_started_total",
    "Total agent runs started",
)

RUNS_COMPLETED = Counter(
    "agent_runs_completed_total",
    "Completed agent runs by operational outcome",
    ["outcome"],
)

ACTIVE_RUNS = Gauge(
    "agent_active_runs",
    "Currently executing agent runs",
)

RUN_DURATION = Histogram(
    "agent_run_duration_seconds",
    "Agent execution duration in seconds",
    ["outcome"],
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30),
)

TOOL_ATTEMPTS = Counter(
    "agent_tool_attempts_total",
    "Number of tool-call attempts",
    ["tool"],
)

TOOL_COMPLETED = Counter(
    "agent_tool_completed_total",
    "Completed tool calls by outcome",
    ["tool", "outcome"],
)

TOOL_DURATION = Histogram(
    "agent_tool_duration_seconds",
    "Tool-call duration in seconds",
    ["tool", "outcome"],
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30),
)


# Initialize known label combinations.

for outcome in ("success", "timeout", "error"):
    RUNS_COMPLETED.labels(outcome=outcome)
    RUN_DURATION.labels(outcome=outcome)

    TOOL_COMPLETED.labels(
        tool="calculator",
        outcome=outcome,
    )

    TOOL_DURATION.labels(
        tool="calculator",
        outcome=outcome,
    )

TOOL_ATTEMPTS.labels(tool="calculator")


# --------------------------------------------------
# Simulated tool
# --------------------------------------------------

def calculator(mode):
    tool_name = "calculator"
    outcome = "error"

    TOOL_ATTEMPTS.labels(tool=tool_name).inc()

    started = time.perf_counter()

    try:
        if mode == "timeout":
            time.sleep(1)
            raise TimeoutError("Simulated tool timeout")

        if mode == "slow":
            time.sleep(12)
        else:
            time.sleep(0.2)

        outcome = "success"
        return 6 * 7

    except TimeoutError:
        outcome = "timeout"
        raise

    finally:
        TOOL_COMPLETED.labels(
            tool=tool_name,
            outcome=outcome,
        ).inc()

        TOOL_DURATION.labels(
            tool=tool_name,
            outcome=outcome,
        ).observe(time.perf_counter() - started)


# --------------------------------------------------
# Simulated agent
# --------------------------------------------------

def run_agent(mode):
    run_id = str(uuid.uuid4())
    outcome = "error"

    RUNS_STARTED.inc()
    ACTIVE_RUNS.inc()

    started = time.perf_counter()

    try:
        answer = calculator(mode)

        # Intentionally introduce a semantic error.
        if mode == "wrong":
            answer = 41

        outcome = "success"

        return 200, {
            "run_id": run_id,
            "status": outcome,
            "answer": answer,
        }

    except TimeoutError:
        outcome = "timeout"

        return 504, {
            "run_id": run_id,
            "status": outcome,
            "answer": None,
        }

    except Exception:
        outcome = "error"

        return 500, {
            "run_id": run_id,
            "status": outcome,
            "answer": None,
        }

    finally:
        RUNS_COMPLETED.labels(
            outcome=outcome,
        ).inc()

        RUN_DURATION.labels(
            outcome=outcome,
        ).observe(time.perf_counter() - started)

        ACTIVE_RUNS.dec()


# --------------------------------------------------
# HTTP application server
# --------------------------------------------------

class AgentHandler(BaseHTTPRequestHandler):

    def do_POST(self):
        modes = {"success", "wrong", "timeout", "slow"}

        prefix = "/run/"
        mode = self.path.removeprefix(prefix)

        if not self.path.startswith(prefix) or mode not in modes:
            self.send_error(404)
            return

        status, result = run_agent(mode)

        body = json.dumps(result).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()

        self.wfile.write(body)


if __name__ == "__main__":

    # Independent HTTP server for Prometheus scraping.
    start_http_server(9464, addr="0.0.0.0")

    # Simulated Agent application server.
    server = ThreadingHTTPServer(
        ("0.0.0.0", 8002),
        AgentHandler,
    )

    print("Agent API listening on port 8002", flush=True)
    print("Metrics exposed on port 9464", flush=True)

    server.serve_forever()