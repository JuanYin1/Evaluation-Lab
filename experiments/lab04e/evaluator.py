
import argparse
import json
import math

from collections import Counter
from pathlib import Path


def identity(event):

    return (
        event["trace_id"],
        event["span_id"],
    )


def read_jsonl(path):

    return [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]


def percentile(values, p):

    if not values:
        return None

    ordered = sorted(values)

    index = max(
        0,
        math.ceil(p / 100 * len(ordered)) - 1,
    )

    return round(ordered[index], 3)


def ratio(numerator, denominator):

    if denominator == 0:
        return None

    return round(
        numerator / denominator * 100,
        3
    )


def evaluate(
    manifest,
    attempts,
    observations,
    observer_summary,
):

    attempt_by_id = {
        identity(event): event
        for event in attempts
    }

    observed_delivery_latencies = []

    for observation in observations:
        attempt_by_id = { identity(event): event for event in attempts}

    observed_delivery_latencies = []

    for observation in observations:

        attempt = attempt_by_id.get(
            identity(observation)
        )

        if attempt is None:
            continue

        if "sent_at" not in attempt:
            continue

        if "observed_at" not in observation:
            continue

        latency_ms = (
            observation["observed_at"]
            - attempt["sent_at"]
        ) * 1000

        if latency_ms >= 0:
            observed_delivery_latencies.append(latency_ms)

    expected = {
        identity(e)
        for e in manifest
    }

    if not expected:
        raise ValueError("Empty manifest")

    if len(expected) != len(manifest):
        raise ValueError("Duplicate manifest identity")

    acknowledged = {
        identity(e)
        for e in attempts
        if e["status"] == "ACKNOWLEDGED"
    }

    unknown = {
        identity(e)
        for e in attempts
        if e["status"] == "UNKNOWN"
    }

    observed = {
        identity(e)
        for e in observations
    }

    visible_counts = Counter()

    for event in observations:

        visible_counts[identity(event)] += (
            event.get("visible_copies", 1)
        )

    missing = expected - observed

    missing_acknowledged = (
        acknowledged & expected
    ) - observed

    unexpected = observed - expected

    duplicate_visible = sum(
        max(0, count - 1)
        for count in visible_counts.values()
    )

    acknowledged_latencies = [
        e["latency_ms"]
        for e in attempts
        if e["status"] == "ACKNOWLEDGED"
    ]

    query_errors = observer_summary.get(
        "unresolved_query_errors", 0
    )

    recorded_attempts = {
        identity(e)
        for e in attempts
    }

    if unexpected or duplicate_visible:

        verdict = "FAIL"

    elif missing:

        verdict = (
            "INCONCLUSIVE"
            if query_errors
            else "DELIVERY_TARGET_NOT_MET"
        )

    elif expected - recorded_attempts:

        verdict = "INCONCLUSIVE"

    else:

        verdict = "DELIVERY_PASS"

    return {
        "generated": len(expected),

        "acknowledged": len(
            acknowledged & expected
        ),

        "unknown_outcomes": len(
            unknown & expected
        ),

        "attempt_status_counts": dict(
            Counter(e["status"] for e in attempts)
        ),

        "observed": len(expected & observed),

        "missing": len(missing),

        "missing_acknowledged": len(
            missing_acknowledged
        ),

        "unexpected": len(unexpected),

        "duplicate_visible_copies": (
            duplicate_visible
        ),

        "completeness_pct": ratio(
            len(expected & observed),
            len(expected),
        ),

        "acknowledged_completeness_pct": ratio(
            len(expected & acknowledged & observed),
            len(expected & acknowledged),
        ),

        "acknowledged_latency_ms": {
            "p50": percentile(
                acknowledged_latencies, 50
            ),
            "p95": percentile(
                acknowledged_latencies, 95
            ),
            "p99": percentile(
                acknowledged_latencies, 99
            ),
        },

        "missing_identities": sorted(missing),

        "verdict": verdict,
        "observed_delivery_latency_ms": {
            "p50": percentile(
                observed_delivery_latencies, 50
            ),
            "p95": percentile(
                observed_delivery_latencies, 95
            ),
            "p99": percentile(
                observed_delivery_latencies, 99
            ),
        },
    }


def main(directory):

    result = evaluate(
        read_jsonl(
            directory / "manifest.jsonl"
        ),
        read_jsonl(
            directory / "attempts.jsonl"
        ),
        read_jsonl(
            directory / "observations.jsonl"
        ),
        json.loads(
            (
                directory / "observer-summary.json"
            ).read_text()
        ),
    )

    output = json.dumps(result, indent=2)

    print(output)

    (directory / "report.json").write_text(
        output
    )


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "directory", type=Path
    )

    main(parser.parse_args().directory)
