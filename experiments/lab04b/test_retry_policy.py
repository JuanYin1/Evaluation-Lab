
import asyncio

import httpx

from retry_policy import (
    RetryPolicy,
    send_with_retry,
    calculate_delay,
    parse_retry_after,
)


def execute(status_codes, policy=None):

    received = []

    def handler(request):

        received.append(request.content)

        status = status_codes[
            min(
                len(received) - 1,
                len(status_codes) - 1,
            )
        ]

        return httpx.Response(
            status,
            json={},
        )

    async def run():

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                handler
            )
        ) as client:

            return await send_with_retry(
                client,
                "http://test/export",
                {"event_id": "event-001"},
                policy or RetryPolicy(
                    initial_delay=0.001,
                    jitter="none",
                ),
            )

    return asyncio.run(run()), received


def test_normal_success():

    result, received = execute([200])

    assert result.status == "ACKNOWLEDGED"
    assert result.attempts == 1
    assert len(received) == 1


def test_transient_failure_recovers():

    result, received = execute([
        503, 503, 200
    ])

    assert result.status == "ACKNOWLEDGED"
    assert result.attempts == 3
    assert len(received) == 3


def test_identity_preserved():

    result, received = execute([
        503, 503, 200
    ])

    # Every retry must contain the
    # same serialized logical payload.
    assert len(received) == 3
    assert all(
        body == received[0]
        for body in received
    )


def test_permanent_failure_not_retried():

    result, received = execute([400])

    assert result.status == "NON_RETRYABLE"
    assert result.attempts == 1


def test_http_500_not_retried():

    result, received = execute([500])

    assert result.status == "NON_RETRYABLE"
    assert result.attempts == 1


def test_attempt_budget():

    result, received = execute(
        [503],
        RetryPolicy(
            max_attempts=3,
            initial_delay=0.001,
            jitter="none",
        ),
    )

    assert result.status == (
        "ATTEMPTS_EXHAUSTED"
    )

    assert len(received) == 3


def test_deadline_prevents_retry():

    result, received = execute(
        [503],
        RetryPolicy(
            max_attempts=10,
            max_elapsed_time=0.5,
            initial_delay=1,
            jitter="none",
        ),
    )

    assert result.status == (
        "DEADLINE_EXCEEDED"
    )

    assert len(received) == 1


def test_partial_success_not_retried():

    received = []

    def handler(request):

        received.append(request)

        return httpx.Response(
            200,
            json={
                "partialSuccess": {
                    "rejectedSpans": "1",
                    "errorMessage": "Invalid span",
                }
            },
        )

    async def run():

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                handler
            )
        ) as client:

            return await send_with_retry(
                client,
                "http://test/export",
                {"event_id": "event-001"},
                RetryPolicy(),
            )

    result = asyncio.run(run())

    assert result.status == (
        "PARTIAL_SUCCESS_RESPONSE"
    )

    assert len(received) == 1


def test_full_jitter_bounds():

    policy = RetryPolicy(
        initial_delay=1,
        max_delay=10,
        jitter="full",
    )

    for _ in range(100):

        delay = calculate_delay(
            policy,
            retry_index=3,
        )

        assert 0 <= delay <= 8


def test_backoff_cap():

    policy = RetryPolicy(
        initial_delay=1,
        max_delay=5,
        jitter="none",
    )

    assert calculate_delay(
        policy, retry_index=10
    ) == 5


def test_retry_after_parser():

    assert parse_retry_after("3") == 3
    assert parse_retry_after("invalid") is None
    assert parse_retry_after(None) is None
