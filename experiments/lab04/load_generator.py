
import argparse
import json
import time
import uuid
import secrets

from pathlib import Path

import httpx


OTLP_ENDPOINT = "http://localhost:4318/v1/traces"


def create_payload(run_id, sequence):

    trace_id = uuid.uuid4().hex
    span_id = secrets.token_hex(8)

    start = time.time_ns()

    payload = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {
                            "key": "service.name",
                            "value": {
                                "stringValue": "lab04-load-generator"
                            },
                        }
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {
                            "name": "lab04"
                        },
                        "spans": [
                            {
                                "traceId": trace_id,
                                "spanId": span_id,
                                "name": "lab04.test",
                                "kind": 1,
                                "startTimeUnixNano": str(start),
                                "endTimeUnixNano": str(
                                    start + 1_000_000
                                ),
                                "attributes": [
                                    {
                                        "key": "experiment.run_id",
                                        "value": {
                                            "stringValue": run_id
                                        },
                                    },
                                    {
                                        "key": "experiment.sequence",
                                        "value": {
                                            "intValue": str(sequence)
                                        },
                                    },
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }

    return trace_id, span_id, payload


def generate(count, rate, output):

    run_id = uuid.uuid4().hex

    accepted = 0
    rejected = 0
    unknown = 0

    with (
        httpx.Client(timeout=3) as client,
        open(output, "w") as manifest,
    ):

        for sequence in range(count):

            trace_id, span_id, payload = create_payload(
                run_id,
                sequence,
            )

            record = {
                "run_id": run_id,
                "sequence": sequence,
                "trace_id": trace_id,
                "span_id": span_id,
            }

            # Record expected evidence before transmission.
            manifest.write(json.dumps(record) + "\n")
            manifest.flush()

            try:

                response = client.post(
                    OTLP_ENDPOINT,
                    json=payload,
                )

                if response.is_success:

                    body = response.json()

                    partial = body.get(
                        "partialSuccess", {}
                    )

                    rejected_spans = int(
                        partial.get("rejectedSpans", 0)
                    )

                    if rejected_spans == 0:
                        accepted += 1
                        status = "ACKNOWLEDGED"
                    else:
                        rejected += 1
                        status = "PARTIALLY_REJECTED"

                else:
                    rejected += 1
                    status = f"HTTP_{response.status_code}"

            except (httpx.HTTPError, ValueError) as exc:

                unknown += 1
                status = f"UNKNOWN: {exc}"

            print(
                f"[{sequence:03d}] "
                f"{trace_id} {status}",
                flush=True,
            )

            time.sleep(1 / rate)

    print("\nExperiment summary:")
    print({
        "run_id": run_id,
        "generated": count,
        "acknowledged": accepted,
        "rejected_responses": rejected,
        "unknown": unknown,
        "manifest": str(output),
    })


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--count", type=int, default=20
    )

    parser.add_argument(
        "--rate", type=float, default=5
    )

    parser.add_argument(
        "--output", type=Path, required=True
    )

    args = parser.parse_args()

    if args.count <= 0 or args.rate <= 0:
        parser.error("count and rate must be positive")

    generate(
        args.count,
        args.rate,
        args.output,
    )
