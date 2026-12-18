
import argparse
import asyncio
import time

from collections import Counter


async def simulate(
    mode,
    count=100,
    producer_rate=20,
    consumer_rate=5,
    capacity=10,
):

    queue = asyncio.Queue(
        maxsize=0 if mode == "unbounded"
        else capacity
    )

    stats = Counter()

    accepted = set()
    rejected = set()
    observed = []

    waiting_times = []

    origin = time.monotonic()

    async def producer():

        for event_id in range(count):

            await asyncio.sleep(
                1 / producer_rate
            )

            stats["generated"] += 1

            started = time.monotonic()

            if mode == "reject":

                try:

                    queue.put_nowait(event_id)

                except asyncio.QueueFull:

                    rejected.add(event_id)

                    print(
                        f"REJECTED {event_id}",
                        flush=True,
                    )

                    continue

            else:

                # In block mode, this waits
                # whenever the queue is full.
                await queue.put(event_id)

            accepted.add(event_id)

            waiting_times.append(
                time.monotonic() - started
            )

            stats["max_queue_size"] = max(
                stats["max_queue_size"],
                queue.qsize(),
            )

        stats["producer_finished_ms"] = int(
            (time.monotonic() - origin) * 1000
        )

    async def consumer():

        while True:

            event_id = await queue.get()

            try:

                # Simulate a slow backend.
                await asyncio.sleep(
                    1 / consumer_rate
                )

                observed.append(event_id)

            finally:

                queue.task_done()

    worker = asyncio.create_task(consumer())

    try:

        await producer()

        # Wait until all admitted work finishes.
        await queue.join()

    finally:

        worker.cancel()

        await asyncio.gather(
            worker,
            return_exceptions=True,
        )

    observed_ids = set(observed)

    expected = set(range(count))

    result = {
        "mode": mode,

        "generated": len(expected),

        "accepted": len(accepted),

        "rejected": len(rejected),

        "observed": len(observed_ids),

        "missing": len(
            expected - observed_ids
        ),

        "missing_accepted": len(
            accepted - observed_ids
        ),

        "max_queue_size": (
            stats["max_queue_size"]
        ),

        "max_admission_wait_ms": round(
            max(waiting_times, default=0)
            * 1000, 2
        ),

        "producer_finished_seconds": (
            stats["producer_finished_ms"]
            / 1000
        ),

        "total_elapsed_seconds": round(
            time.monotonic() - origin,
            2,
        ),
    }

    print(result)

    assert accepted.isdisjoint(rejected)

    assert accepted | rejected == expected

    assert observed_ids == accepted

    assert len(observed) == len(observed_ids)

    if mode != "unbounded":

        assert (
            stats["max_queue_size"]
            <= capacity
        )


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--mode",
        choices=[
            "unbounded",
            "block",
            "reject",
        ],
        required=True,
    )

    args = parser.parse_args()

    asyncio.run(
        simulate(mode=args.mode)
    )
