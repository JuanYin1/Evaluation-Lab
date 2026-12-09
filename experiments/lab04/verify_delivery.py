
import argparse
import json
import time

from pathlib import Path

import httpx


JAEGER_URL = "http://localhost:16686"


def verify_span(client, record):

    url = (
        f"{JAEGER_URL}/api/traces/"
        f"{record['trace_id']}"
    )

    try:
        response = client.get(url)

        if response.status_code == 404:
            return "MISSING"

        response.raise_for_status()

        traces = response.json().get("data") or []

        for trace in traces:

            for span in trace.get("spans", []):

                if (
                    span["traceID"] == record["trace_id"]
                    and span["spanID"] == record["span_id"]
                ):
                    return "FOUND"

        return "MISSING"

    except (httpx.HTTPError, ValueError, KeyError):

        return "QUERY_ERROR"


def verify(manifest_path, wait):

    records = [
        json.loads(line)
        for line in Path(manifest_path)
        .read_text()
        .splitlines()
        if line.strip()
    ]

    if not records:
        raise ValueError("Manifest is empty")

    pending = records.copy()
    found = []
    last_status = {}

    deadline = time.monotonic() + wait

    with httpx.Client(timeout=3) as client:

        while pending:

            remaining = []

            for record in pending:

                status = verify_span(client, record)

                last_status[record["trace_id"]] = status

                if status == "FOUND":
                    found.append(record)

                else:
                    remaining.append(record)

            pending = remaining

            if not pending or time.monotonic() >= deadline:
                break

            time.sleep(1)

    missing = [
        record for record in pending
        if last_status[record["trace_id"]] == "MISSING"
    ]

    unknown = [
        record for record in pending
        if last_status[record["trace_id"]] == "QUERY_ERROR"
    ]

    total = len(records)

    print("\nDelivery verification:")

    print(json.dumps({
        "generated": total,
        "found": len(found),
        "not_observed_by_deadline": len(missing),
        "query_errors": len(unknown),
        "observed_delivery_rate": round(
            len(found) / total * 100, 2
        ),
        "verdict": (
            "PASS" if len(found) == total
            else "INCONCLUSIVE" if unknown
            else "DELIVERY_TARGET_NOT_MET"
        ),
    }, indent=2))

    for record in missing:

        print(
            "MISSING:",
            record["sequence"],
            record["trace_id"],
        )

    for record in unknown:

        print(
            "QUERY_ERROR:",
            record["sequence"],
            record["trace_id"],
        )


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("manifest")

    parser.add_argument(
        "--wait", type=float, default=15
    )

    args = parser.parse_args()

    verify(args.manifest, args.wait)
