
import argparse
import asyncio
import json
import secrets
import time
import uuid

from pathlib import Path

import httpx


def create_event(run_id, sequence):

    trace_id = uuid.uuid4().hex
    span_id = secrets.token_hex(8)

    start = time.time_ns()

    expected = {
        "run_id": run_id,
        "sequence": sequence,
        "trace_id": trace_id,
        "span_id": span_id,
    }

    payload = {
        "resourceSpans": [{
            "resource": {
                "attributes": [{
                    "key": "service.name",
                    "value": {
                        "stringValue": "lab04e-benchmark"
                    }
                }]
            },
            "scopeSpans": [{
                "scope": {
                    "name": "lab04e"
                },
                "spans": [{
                    "traceId": trace_id,
                    "spanId": span_id,
                    "name": "lab04e.request",
                    "kind": 1,
                    "startTimeUnixNano": str(start),
                    "endTimeUnixNano": str(start + 1000),
                    "attributes": [
                        {
                            "key": "experiment.run_id",
                            "value": {
                                "stringValue": run_id
                            }
                        },
                        {
                            "key": "experiment.sequence",
                            "value": {
                                "intValue": str(sequence)
                            }
                        }
                    ]
                }]
            }]
        }]
    }

    return expected, payload


async def send_event(
    client,
    endpoint,
    expected,
    payload,
    semaphore,
    scheduled_at,
    output,
):

    async with semaphore:

        started = time.monotonic()

        result = {
            **expected,
            "sent_at": time.time(),
            "client_wait_ms": (
                started - scheduled_at
            ) * 1000,
        }

        try:

            response = await client.post(
                endpoint,
                json=payload,
            )

            result["http_status"] = (
                response.status_code
            )

            if response.status_code == 200:

                body = response.json()

                if not isinstance(body, dict):
                    raise ValueError("Invalid OTLP response")

                partial = (
                    body.get("partialSuccess")
                    or body.get("partial_success")
                    or {}
                )

                rejected = int(
                    partial.get(
                        "rejectedSpans",
                        partial.get("rejected_spans", 0)
                    )
                )

                result["status"] = (
                    "ACKNOWLEDGED"
                    if rejected == 0
                    else "PARTIALLY_REJECTED"
                )

            else:

                result["status"] = "HTTP_ERROR"

        except (httpx.HTTPError, ValueError) as error:

            result["status"] = "UNKNOWN"

            result["error"] = (
                type(error).__name__
            )

        result["latency_ms"] = (
            time.monotonic() - started
        ) * 1000

        result["completed_at"] = time.time()

        output.write(json.dumps(result) + "\n")
        output.flush()

        return result


async def generate(args):

    args.output.mkdir(
        parents=True,
        exist_ok=False,
    )

    run_id = uuid.uuid4().hex

    semaphore = asyncio.Semaphore(
        args.concurrency
    )

    tasks = []

    async with httpx.AsyncClient(
        timeout=args.timeout
    ) as client:

        with (
            open(args.output / "manifest.jsonl", "w")
            as manifest,
            open(args.output / "attempts.jsonl", "w")
            as attempts,
        ):

            origin = time.monotonic()

            for sequence in range(args.count):

                scheduled_at = (
                    origin + sequence / args.rate
                )

                await asyncio.sleep(
                    max(
                        0,
                        scheduled_at - time.monotonic()
                    )
                )

                expected, payload = create_event(
                    run_id,
                    sequence,
                )

                # Record expected identity before sending.
                manifest.write(
                    json.dumps(expected) + "\n"
                )

                manifest.flush()

                tasks.append(asyncio.create_task(
                    send_event(
                        client,
                        args.endpoint,
                        expected,
                        payload,
                        semaphore,
                        scheduled_at,
                        attempts,
                    )
                ))

            results = await asyncio.gather(*tasks)

    print({
        "run_id": run_id,
        "generated": args.count,
        "acknowledged": sum(
            r["status"] == "ACKNOWLEDGED"
            for r in results
        ),
        "output": str(args.output),
        "elapsed_seconds": round(
            time.monotonic() - origin,
            3
        ),
    })


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--endpoint",
        default="http://127.0.0.1:4318/v1/traces",
    )

    parser.add_argument(
        "--count", type=int, default=100
    )

    parser.add_argument(
        "--rate", type=float, default=20
    )

    parser.add_argument(
        "--concurrency", type=int, default=10
    )

    parser.add_argument(
        "--timeout", type=float, default=5
    )

    parser.add_argument(
        "--output", type=Path, required=True
    )

    args = parser.parse_args()

    if min(
        args.count,
        args.rate,
        args.concurrency,
        args.timeout,
    ) <= 0:

        parser.error("Arguments must be positive")

    asyncio.run(generate(args))
