
import asyncio
import hashlib
import json
import sqlite3

from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse


app = FastAPI()

DB_PATH = Path(__file__).with_name(
    "retry_lab.db"
)

attempt_counts = defaultdict(int)


def init_db():

    with sqlite3.connect(DB_PATH) as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS writes (
                id INTEGER PRIMARY KEY,
                event_id TEXT NOT NULL,
                payload TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS unique_writes (
                event_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                payload_hash TEXT NOT NULL
            );
        """)


init_db()


def store_event(payload, idempotent):

    event_id = payload["event_id"]

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )

    digest = hashlib.sha256(
        serialized.encode()
    ).hexdigest()

    with sqlite3.connect(DB_PATH) as conn:

        if idempotent:

            cursor = conn.execute(
                """
                INSERT INTO unique_writes (
                    event_id, payload, payload_hash
                )
                VALUES (?, ?, ?)
                ON CONFLICT(event_id) DO NOTHING
                """,
                (event_id, serialized, digest),
            )

            existing = conn.execute(
                """
                SELECT payload_hash
                FROM unique_writes
                WHERE event_id = ?
                """,
                (event_id,),
            ).fetchone()

            if existing[0] != digest:

                return "CONFLICT"

            return (
                "INSERTED"
                if cursor.rowcount == 1
                else "DEDUPLICATED"
            )

        conn.execute(
            """
            INSERT INTO writes (
                event_id, payload
            )
            VALUES (?, ?)
            """,
            (event_id, serialized),
        )

        return "INSERTED"


@app.post("/export")
async def export(
    payload: dict,
    x_fault: str = Header("normal"),
    x_idempotent: bool = Header(False),
):

    event_id = payload.get("event_id")

    if not event_id:
        return JSONResponse(
            {"message": "Missing event_id"},
            status_code=400,
        )

    attempt_counts[event_id] += 1
    attempt = attempt_counts[event_id]

    print(
        f"event={event_id} "
        f"attempt={attempt} "
        f"fault={x_fault}",
        flush=True,
    )

    if x_fault == "permanent":

        return JSONResponse(
            {"message": "Invalid payload"},
            status_code=400,
        )

    if x_fault == "unavailable":

        return JSONResponse(
            {"message": "Unavailable"},
            status_code=503,
        )

    if x_fault == "transient" and attempt <= 2:

        return JSONResponse(
            {"message": "Temporary failure"},
            status_code=503,
        )

    if x_fault == "throttled" and attempt == 1:

        return JSONResponse(
            {"message": "Rate limited"},
            status_code=429,
            headers={"Retry-After": "2"},
        )

    if x_fault == "partial":

        return JSONResponse(
            {
                "partialSuccess": {
                    "rejectedSpans": "1",
                    "errorMessage": "Rejected test span",
                }
            },
            status_code=200,
        )

    outcome = store_event(
        payload,
        idempotent=x_idempotent,
    )

    print(
        f"Storage result: {outcome}",
        flush=True,
    )

    if outcome == "CONFLICT":

        return JSONResponse(
            {
                "message": (
                    "Same event ID, different payload"
                )
            },
            status_code=409,
        )

    if x_fault == "lost_ack" and attempt == 1:

        # The database transaction has committed.
        # But the client will stop waiting
        # before this response arrives.
        await asyncio.sleep(3)

    return {}


@app.get("/events/{event_id}")
def inspect_event(event_id: str):

    with sqlite3.connect(DB_PATH) as conn:

        ordinary_count = conn.execute(
            """
            SELECT COUNT(*) FROM writes
            WHERE event_id = ?
            """,
            (event_id,),
        ).fetchone()[0]

        unique_count = conn.execute(
            """
            SELECT COUNT(*) FROM unique_writes
            WHERE event_id = ?
            """,
            (event_id,),
        ).fetchone()[0]

    return {
        "event_id": event_id,
        "received_attempts": attempt_counts[event_id],
        "ordinary_writes": ordinary_count,
        "idempotent_writes": unique_count,
    }
