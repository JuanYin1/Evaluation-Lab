
import argparse
import json
import os
import signal
import sqlite3

from pathlib import Path

from durable_queue import DurableQueue


def crash():

    print("Injecting SIGKILL", flush=True)

    os.kill(
        os.getpid(),
        signal.SIGKILL,
    )


def init_backend(path):

    conn = sqlite3.connect(path)

    try:

        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS effects (
                id INTEGER PRIMARY KEY,
                event_id TEXT NOT NULL,
                payload TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS deduplicated_effects (
                event_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            )
        """)

        conn.commit()

    finally:

        conn.close()


def deliver(path, event, idempotent):

    conn = sqlite3.connect(path)

    serialized = json.dumps(
        event["payload"],
        sort_keys=True,
        separators=(",", ":"),
    )

    try:

        conn.execute("PRAGMA synchronous=FULL")

        if idempotent:

            conn.execute("""
                INSERT INTO deduplicated_effects (
                    event_id, payload
                )
                VALUES (?, ?)
                ON CONFLICT(event_id)
                DO NOTHING
            """, (
                event["event_id"],
                serialized,
            ))

            existing = conn.execute("""
                SELECT payload
                FROM deduplicated_effects
                WHERE event_id = ?
            """, (
                event["event_id"],
            )).fetchone()

            if existing[0] != serialized:

                raise ValueError(
                    "Conflicting payload"
                )

        else:

            conn.execute("""
                INSERT INTO effects (
                    event_id, payload
                )
                VALUES (?, ?)
            """, (
                event["event_id"],
                serialized,
            ))

        conn.commit()

        print(
            "Backend commit completed",
            flush=True,
        )

    finally:

        conn.close()


def inspect_backend(path):

    conn = sqlite3.connect(path)

    try:

        ordinary = conn.execute("""
            SELECT event_id, COUNT(*)
            FROM effects
            GROUP BY event_id
        """).fetchall()

        unique = conn.execute("""
            SELECT event_id, COUNT(*)
            FROM deduplicated_effects
            GROUP BY event_id
        """).fetchall()

        return {
            "ordinary_effects": dict(ordinary),
            "idempotent_effects": dict(unique),
        }

    finally:

        conn.close()


def run(args):

    directory = Path(args.directory)

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    queue = DurableQueue(
        directory / "queue.db"
    )

    backend = directory / "backend.db"

    init_backend(backend)

    event_id = "event-001"

    payload = {
        "operation": "agent.retrieve",
        "result_count": 3,
    }

    if args.action == "enqueue":

        if args.fault == "before_commit":

            with queue.connection() as conn:

                conn.execute("""
                    INSERT INTO queue (
                        event_id, payload
                    )
                    VALUES (?, ?)
                """, (
                    event_id,
                    json.dumps(
                        payload,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                ))

                crash()

        queue.enqueue(event_id, payload)

        if args.fault == "after_enqueue":

            crash()

        print(
            "Producer received enqueue success"
        )

    elif args.action == "consume":

        event = queue.claim()

        if event is None:

            print("No pending request")
            return

        print(
            "Claimed:",
            event,
            flush=True,
        )

        if args.fault == "after_claim":

            crash()

        deliver(
            backend,
            event,
            args.idempotent,
        )

        if args.fault == "after_delivery":

            crash()

        queue.acknowledge(
            event["event_id"]
        )

        if args.fault == "after_ack":

            crash()

        print("Delivery acknowledged")

    elif args.action == "recover":

        recovered = queue.recover()

        print(
            f"Recovered {recovered} requests"
        )

    elif args.action == "inspect":

        print(json.dumps({
            "queue": queue.inspect(),
            "backend": inspect_backend(
                backend
            ),
        }, indent=2))


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "action",
        choices=[
            "enqueue",
            "consume",
            "recover",
            "inspect",
        ],
    )

    parser.add_argument(
        "--directory",
        required=True,
    )

    parser.add_argument(
        "--fault",
        default="none",
        choices=[
            "none",
            "before_commit",
            "after_enqueue",
            "after_claim",
            "after_delivery",
            "after_ack",
        ],
    )

    parser.add_argument(
        "--idempotent",
        action="store_true",
    )

    run(parser.parse_args())
