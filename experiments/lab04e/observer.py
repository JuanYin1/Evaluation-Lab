
import argparse
import json
import time

from pathlib import Path

import httpx


def read_jsonl(path):

    with open(path) as file:

        return [
            json.loads(line)
            for line in file
            if line.strip()
        ]


def observe(client, backend, expected):

    trace_id = expected["trace_id"]

    response = client.get(
        f"{backend}/api/traces/{trace_id}"
    )

    if response.status_code == 404:
        return []

    response.raise_for_status()

    matches = []

    for trace in response.json()["data"]:

        for span in trace["spans"]:

            if (
                span["traceID"] == trace_id
                and span["spanID"] == expected["span_id"]
            ):

                matches.append(span)

    return matches


def main(args):

    expected = read_jsonl(
        args.directory / "manifest.jsonl"
    )

    pending = {
        (e["trace_id"], e["span_id"]): e
        for e in expected
    }

    deadline = time.monotonic() + args.wait

    query_errors = 0

    unresolved_errors = set()

    with (
        httpx.Client(timeout=2) as client,
        open(
            args.directory / "observations.jsonl",
            "w"
        ) as output,
    ):

        while pending:

            for identity, event in list(
                pending.items()
            ):

                try:

                    matches = observe(
                        client,
                        args.backend,
                        event,
                    )

                    unresolved_errors.discard(identity)

                except (
                    httpx.HTTPError,
                    ValueError,
                    KeyError,
                ):

                    query_errors += 1
                    unresolved_errors.add(identity)
                    continue

                if matches:

                    output.write(json.dumps({
                        **event,
                        "observed_at": time.time(),
                        "visible_copies": len(matches),
                        "operation_name": (
                            matches[0]["operationName"]
                        ),
                    }) + "\n")

                    output.flush()

                    del pending[identity]

            if (
                not pending
                or time.monotonic() >= deadline
            ):
                break

            time.sleep(1)

    summary = {
        "expected": len(expected),
        "observed": len(expected) - len(pending),
        "not_observed": len(pending),
        "query_errors": query_errors,
        "unresolved_query_errors": len(
            unresolved_errors
        ),
    }

    (args.directory / "observer-summary.json").write_text(
        json.dumps(summary, indent=2)
    )

    print(summary)


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "directory", type=Path
    )

    parser.add_argument(
        "--backend",
        default="http://127.0.0.1:16686",
    )

    parser.add_argument(
        "--wait", type=float, default=30
    )

    main(parser.parse_args())
