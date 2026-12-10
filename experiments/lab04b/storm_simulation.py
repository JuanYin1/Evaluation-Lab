
import math
import random

from collections import Counter


def simulate(
    clients=1000,
    retries=5,
    strategy="exponential",
    seed=42,
):

    rng = random.Random(seed)

    retry_timestamps = []

    for _ in range(clients):

        elapsed = 0.0

        for retry_index in range(retries):

            backoff = min(
                10,
                1 * 2 ** retry_index,
            )

            if strategy == "fixed":

                delay = 1

            elif strategy == "full_jitter":

                delay = rng.uniform(
                    0, backoff
                )

            elif strategy == "equal_jitter":

                delay = (
                    backoff / 2
                    + rng.uniform(0, backoff / 2)
                )

            else:

                delay = backoff

            elapsed += delay

            retry_timestamps.append(
                elapsed
            )

    # Fixed 100-ms time buckets.
    buckets = Counter(
        math.floor(t * 10)
        for t in retry_timestamps
    )

    peak = max(
        buckets.values(),
        default=0,
    )

    return {
        "strategy": strategy,
        "total_retries": len(retry_timestamps),
        "peak_retries_per_100ms": peak,
        "completion_time": round(
            max(retry_timestamps, default=0),
            2,
        ),
    }


if __name__ == "__main__":

    for strategy in [
        "fixed",
        "exponential",
        "full_jitter",
        "equal_jitter",
    ]:

        print(simulate(
            strategy=strategy
        ))
