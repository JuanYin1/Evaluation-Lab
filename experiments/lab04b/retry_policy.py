
import asyncio
import random
import time

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx


# Based on the current OTLP/HTTP specification.
RETRYABLE_STATUS = {
    408, 429, 502, 503, 504
}


@dataclass(frozen=True)
class RetryPolicy:

    max_attempts: int = 5
    attempt_timeout: float = 2.0
    max_elapsed_time: float = 15.0

    initial_delay: float = 0.5
    max_delay: float = 5.0
    multiplier: float = 2.0

    jitter: str = "full"

    def __post_init__(self):

        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")

        if min(
            self.attempt_timeout,
            self.max_elapsed_time,
            self.initial_delay,
            self.max_delay,
        ) <= 0:
            raise ValueError("Time values must be positive")

        if self.multiplier < 1:
            raise ValueError("multiplier must be >= 1")

        if self.jitter not in {
            "none", "full", "equal"
        }:
            raise ValueError("Unsupported jitter strategy")


@dataclass
class RetryResult:

    status: str
    attempts: int
    elapsed: float
    history: list
    outcome_uncertain: bool


def calculate_delay(policy, retry_index):

    backoff = min(
        policy.max_delay,
        policy.initial_delay
        * policy.multiplier ** retry_index,
    )

    if policy.jitter == "full":
        return random.uniform(0, backoff)

    if policy.jitter == "equal":
        return backoff / 2 + random.uniform(
            0, backoff / 2
        )

    return backoff


def parse_retry_after(value):

    if not value:
        return None

    try:
        return max(0, int(value))

    except ValueError:
        pass

    try:
        target = parsedate_to_datetime(value)

        if target.tzinfo is None:
            target = target.replace(
                tzinfo=timezone.utc
            )

        return max(
            0,
            (
                target
                - datetime.now(timezone.utc)
            ).total_seconds(),
        )

    except (ValueError, TypeError, OverflowError):
        return None


async def send_with_retry(
    client,
    endpoint,
    payload,
    policy,
    headers=None,
):

    started = time.monotonic()
    deadline = started + policy.max_elapsed_time

    history = []
    attempts = 0
    uncertain = False

    def result(status):

        return RetryResult(
            status=status,
            attempts=attempts,
            elapsed=round(
                time.monotonic() - started, 3
            ),
            history=history,
            outcome_uncertain=uncertain,
        )

    for index in range(policy.max_attempts):

        remaining = deadline - time.monotonic()

        if remaining <= 0:
            return result("DEADLINE_EXCEEDED")

        timeout = min(
            remaining,
            policy.attempt_timeout,
        )

        attempts += 1

        event = {
            "attempt": attempts,
            "started_at": round(
                time.monotonic() - started, 3
            ),
        }

        history.append(event)

        retry_after = None

        try:

            # Python 3.11+.
            # Bound the overall duration of this attempt.
            async with asyncio.timeout(timeout):

                response = await client.post(
                    endpoint,
                    json=payload,
                    headers=headers,
                    timeout=timeout,
                )

        except (
            TimeoutError,
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.RemoteProtocolError,
        ) as exc:

            # Conservative classification:
            # the sender may not know whether
            # the remote side processed the request.
            uncertain = True

            event["outcome"] = (
                type(exc).__name__
            )

        else:

            event["http_status"] = (
                response.status_code
            )

            if response.status_code == 200:

                try:
                    body = response.json()

                    if not isinstance(body, dict):
                        raise ValueError(
                            "Invalid response body"
                        )

                    partial = body.get(
                        "partialSuccess",
                        body.get("partial_success"),
                    )

                except (ValueError, TypeError):

                    uncertain = True

                    return result(
                        "INVALID_RESPONSE"
                    )

                if partial is not None:

                    event["partial_success"] = (
                        partial
                    )

                    # Never automatically replay
                    # a partial-success request.
                    return result(
                        "PARTIAL_SUCCESS_RESPONSE"
                    )

                return result("ACKNOWLEDGED")

            if (
                response.status_code
                not in RETRYABLE_STATUS
            ):
                return result("NON_RETRYABLE")

            retry_after = parse_retry_after(
                response.headers.get(
                    "Retry-After"
                )
            )

        if attempts >= policy.max_attempts:
            return result("ATTEMPTS_EXHAUSTED")

        delay = calculate_delay(
            policy,
            retry_index=index,
        )

        if retry_after is not None:

            # Respect the server's requested wait,
            # even if it exceeds our backoff cap.
            delay = max(delay, retry_after)

        remaining = deadline - time.monotonic()

        event["retry_delay"] = round(delay, 3)

        if delay >= remaining:
            return result("DEADLINE_EXCEEDED")

        await asyncio.sleep(delay)

    return result("ATTEMPTS_EXHAUSTED")
