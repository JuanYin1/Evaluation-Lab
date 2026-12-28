import argparse
import json
import random
import time
import urllib.request
import urllib.error

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


BASE_URL = "http://127.0.0.1:8002"


def execute(sequence, mode):

    started = time.perf_counter()

    request = urllib.request.Request(
        f"{BASE_URL}/run/{mode}",
        method="POST",
    )

    result = {
        "sequence": sequence,
        "mode": mode,
        "http_status": None,
        "response": None,
        "transport_error": None,
    }

    try:
        with urllib.request.urlopen(
            request,
            timeout=20,
        ) as response:

            result["http_status"] = response.status
            result["response"] = json.load(response)

    except urllib.error.HTTPError as error:

        result["http_status"] = error.code

        try:
            result["response"] = json.load(error)
        except ValueError:
            pass

    except (OSError, ValueError) as error:

        result["transport_error"] = str(error)

    result["latency_seconds"] = (
        time.perf_counter() - started
    )

    return result


def generate(count, rate, workers, scenario, output):

    rng = random.Random(42)

    if scenario == "healthy":
        modes = ["success"] * count

    elif scenario == "degraded":
        failures = int(count * 0.2)

        modes = (
            ["timeout"] * failures
            + ["success"] * (count - failures)
        )

    elif scenario == "semantic":
        wrong = int(count * 0.2)

        modes = (
            ["wrong"] * wrong
            + ["success"] * (count - wrong)
        )

    elif scenario == "slow":
        slow = int(count * 0.2)

        modes = (
            ["slow"] * slow
            + ["success"] * (count - slow)
        )

    rng.shuffle(modes)

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    results = []

    started = time.perf_counter()

    # Exclusive creation prevents accidental overwrite.
    with output.open("x") as file:

        with ThreadPoolExecutor(
            max_workers=workers
        ) as pool:

            futures = []

            for sequence, mode in enumerate(modes):

                scheduled = started + sequence / rate

                time.sleep(
                    max(
                        0,
                        scheduled - time.perf_counter(),
                    )
                )

                future = pool.submit(
                    execute,
                    sequence,
                    mode,
                )

                futures.append(future)

            for future in futures:

                result = future.result()

                results.append(result)

                file.write(
                    json.dumps(result) + "\n"
                )

                file.flush()

    elapsed = time.perf_counter() - started

    print(json.dumps({
        "scenario": scenario,
        "requests": len(results),
        "elapsed_seconds": elapsed,
        "achieved_throughput": len(results) / elapsed,
        "http_status_counts": dict(
            Counter(
                str(r["http_status"])
                for r in results
            )
        ),
        "transport_errors": sum(
            r["transport_error"] is not None
            for r in results
        ),
        "output": str(output),
    }, indent=2))


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--count", type=int, default=120
    )

    parser.add_argument(
        "--rate", type=float, default=2
    )

    parser.add_argument(
        "--workers", type=int, default=20
    )

    parser.add_argument(
        "--scenario",
        choices=[
            "healthy",
            "degraded",
            "semantic",
            "slow",
        ],
        default="healthy",
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    if min(args.count, args.rate, args.workers) <= 0:
        parser.error("count, rate and workers must be positive")

    generate(
        args.count,
        args.rate,
        args.workers,
        args.scenario,
        args.output,
    )