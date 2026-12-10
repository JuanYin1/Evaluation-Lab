
import argparse
import asyncio
import json
import uuid

from dataclasses import asdict

import httpx

from retry_policy import (
    RetryPolicy,
    send_with_retry,
)


SERVER = "http://127.0.0.1:8002"


async def run(args):

    event_id = uuid.uuid4().hex

    # Create the payload exactly once.
    # Every retry uses the same event identity.
    payload = {
        "event_id": event_id,
        "operation": "agent.retrieve",
        "result_count": 3,
    }

    policy = RetryPolicy(
        max_attempts=args.attempts,
        attempt_timeout=1,
        max_elapsed_time=args.budget,
        initial_delay=0.5,
        max_delay=4,
        jitter=args.jitter,
    )

    headers = {
        "X-Fault": args.fault,
        "X-Idempotent": str(
            args.idempotent
        ).lower(),
    }

    print("Expected event:", event_id)

    async with httpx.AsyncClient() as client:

        result = await send_with_retry(
            client,
            SERVER + "/export",
            payload,
            policy,
            headers=headers,
        )

        print("\nClient result:")

        print(json.dumps(
            asdict(result),
            indent=2,
        ))

        # Independent verification of
        # what the backend actually stored.
        response = await client.get(
            SERVER + f"/events/{event_id}",
            timeout=3,
        )

        response.raise_for_status()

        evidence = response.json()

        print("\nBackend evidence:")

        print(json.dumps(
            evidence,
            indent=2,
        ))


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--fault",
        default="normal",
        choices=[
            "normal",
            "transient",
            "permanent",
            "throttled",
            "partial",
            "unavailable",
            "lost_ack",
        ],
    )

    parser.add_argument(
        "--attempts", type=int, default=5
    )

    parser.add_argument(
        "--budget", type=float, default=15
    )

    parser.add_argument(
        "--jitter",
        choices=["none", "full", "equal"],
        default="none",
    )

    parser.add_argument(
        "--idempotent",
        action="store_true",
    )

    asyncio.run(
        run(parser.parse_args())
    )
