
import argparse
import json
import os
import signal
import sqlite3
import time

from pathlib import Path
from confluent_kafka import Consumer


TOPIC = "lab04d-events"


def crash():

    print("Injecting SIGKILL", flush=True)

    os.kill(
        os.getpid(),
        signal.SIGKILL,
    )


def store_effect(path, event, idempotent):

    with sqlite3.connect(path) as conn:

        conn.execute("PRAGMA synchronous=FULL")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS effects (
                id INTEGER PRIMARY KEY,
                event_id TEXT NOT NULL,
                payload TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS unique_effects (
                event_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            )
        """)

        payload = json.dumps(
            event,
            sort_keys=True,
        )

        if idempotent:

            cursor = conn.execute("""
                INSERT INTO unique_effects
                    (event_id, payload)
                VALUES (?, ?)
                ON CONFLICT(event_id) DO NOTHING
            """, (event["event_id"], payload))

            existing = conn.execute("""
                SELECT payload
                FROM unique_effects
                WHERE event_id = ?
            """, (event["event_id"],)).fetchone()

            if existing[0] != payload:
                raise ValueError("Conflicting event payload")

            inserted = cursor.rowcount == 1

        else:

            conn.execute("""
                INSERT INTO effects
                    (event_id, payload)
                VALUES (?, ?)
            """, (event["event_id"], payload))

            inserted = True

    print({
        "event_id": event["event_id"],
        "effect": "INSERTED" if inserted
                  else "DEDUPLICATED",
    }, flush=True)


def commit_offset(consumer, message):

    offsets = consumer.commit(
        message=message,
        asynchronous=False,
    )

    for offset in offsets or []:

        if offset.error is not None:
            raise RuntimeError(str(offset.error))

    print({
        "partition": message.partition(),
        "committed_next_offset": message.offset() + 1,
    }, flush=True)


def run(args):

    consumer = Consumer({
        "bootstrap.servers": "127.0.0.1:9092",
        "broker.address.family": "v4",

        "group.id": args.group,
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
        "enable.auto.offset.store": False,
    })
    consumer.subscribe([TOPIC])

    processed = 0
    deadline = time.monotonic() + args.timeout

    try:

        while processed < args.count:

            if time.monotonic() >= deadline:
                print("Consumption deadline reached")
                break

            message = consumer.poll(1.0)

            if message is None:
                continue

            if message.error():
                raise RuntimeError(str(message.error()))

            event = json.loads(message.value())

            print({
                "event_id": event["event_id"],
                "partition": message.partition(),
                "offset": message.offset(),
            }, flush=True)

            if args.fault == "commit-before-effect":

                commit_offset(consumer, message)

                crash()

            store_effect(
                args.db,
                event,
                args.idempotent,
            )

            if args.fault == "effect-before-commit":

                crash()

            commit_offset(consumer, message)

            processed += 1

    finally:

        consumer.close()

    print({"processed": processed})


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--group", required=True)

    parser.add_argument(
        "--db",
        type=Path,
        default=Path("experiments/lab04d/backend.db"),
    )

    parser.add_argument(
        "--count",
        type=int,
        default=6,
    )

    parser.add_argument(
        "--timeout",
        type=float,
        default=30,
    )

    parser.add_argument(
        "--fault",
        choices=[
            "none",
            "commit-before-effect",
            "effect-before-commit",
        ],
        default="none",
    )

    parser.add_argument(
        "--idempotent",
        action="store_true",
    )

    run(parser.parse_args())
