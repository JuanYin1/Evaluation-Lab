import argparse
import json
import math

from pathlib import Path


def percentile(values, q):

    if not values:
        return None

    ordered = sorted(values)

    index = math.ceil(q * len(ordered)) - 1

    return ordered[index]


def evaluate(path):

    records = [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]

    total = len(records)

    if total == 0:
        raise ValueError("No workload evidence")

    successful = 0
    failed = 0
    unknown = 0

    correct = 0
    incorrect = 0
    semantic_unknown = 0

    latencies = []

    for record in records:

        status = record["http_status"]
        response = record["response"]

        latencies.append(
            record["latency_seconds"]
        )

        if status is None:
            unknown += 1
            semantic_unknown += 1

        elif status != 200:
            failed += 1
            semantic_unknown += 1

        else:
            successful += 1

            if not isinstance(response, dict):
                semantic_unknown += 1

            elif response.get("answer") == 42:
                correct += 1

            else:
                incorrect += 1

    evaluated = correct + incorrect

    report = {
        "total_requests": total,

        "operational": {
            "success": successful,
            "failure": failed,
            "unknown": unknown,
            "observed_success_ratio": successful / total,
            "observed_failure_ratio": failed / total,
        },

        "semantic": {
            "pass": correct,
            "fail": incorrect,
            "inconclusive": semantic_unknown,
            "evaluation_coverage": evaluated / total,
            "correctness_among_evaluated": (
                correct / evaluated
                if evaluated
                else None
            ),
        },

        "client_latency_seconds": {
            "mean": sum(latencies) / len(latencies),
            "p50": percentile(latencies, 0.50),
            "p95": percentile(latencies, 0.95),
            "p99": percentile(latencies, 0.99),
        },
    }

    return report


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "input",
        type=Path,
    )

    args = parser.parse_args()

    print(json.dumps(
        evaluate(args.input),
        indent=2,
    ))