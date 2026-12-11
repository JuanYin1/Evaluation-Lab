
import json
import sqlite3

from contextlib import contextmanager
from pathlib import Path


class DurableQueue:

    def __init__(self, path):

        self.path = Path(path)

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with self.connection() as conn:

            conn.execute(
                "PRAGMA journal_mode=WAL"
            )

            conn.execute("""
                CREATE TABLE IF NOT EXISTS queue (
                    event_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,

                    state TEXT NOT NULL
                        DEFAULT 'PENDING'
                        CHECK (
                            state IN (
                                'PENDING',
                                'IN_FLIGHT',
                                'ACKNOWLEDGED'
                            )
                        ),

                    attempts INTEGER NOT NULL
                        DEFAULT 0
                )
            """)

    @contextmanager
    def connection(self):

        conn = sqlite3.connect(
            self.path,
            timeout=5,
        )

        try:

            conn.row_factory = sqlite3.Row

            # This setting is connection-specific.
            conn.execute(
                "PRAGMA synchronous=FULL"
            )

            yield conn

            conn.commit()

        except BaseException:

            conn.rollback()
            raise

        finally:

            conn.close()

    def enqueue(self, event_id, payload):

        serialized = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
        )

        with self.connection() as conn:

            conn.execute("""
                INSERT INTO queue (
                    event_id, payload
                )
                VALUES (?, ?)
                ON CONFLICT(event_id)
                DO NOTHING
            """, (event_id, serialized))

            existing = conn.execute("""
                SELECT payload
                FROM queue
                WHERE event_id = ?
            """, (event_id,)).fetchone()

            if existing["payload"] != serialized:

                raise ValueError(
                    "Conflicting event identity"
                )

        # Successful return happens after commit.
        return event_id

    def claim(self):

        with self.connection() as conn:

            # Acquire a write reservation before
            # selecting and updating the record.
            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute("""
                SELECT event_id, payload, attempts
                FROM queue
                WHERE state = 'PENDING'
                ORDER BY rowid
                LIMIT 1
            """).fetchone()

            if row is None:
                return None

            conn.execute("""
                UPDATE queue
                SET
                    state = 'IN_FLIGHT',
                    attempts = attempts + 1
                WHERE event_id = ?
            """, (row["event_id"],))

            return {
                "event_id": row["event_id"],
                "payload": json.loads(
                    row["payload"]
                ),
                "attempts": row["attempts"] + 1,
            }

    def acknowledge(self, event_id):

        with self.connection() as conn:

            cursor = conn.execute("""
                UPDATE queue
                SET state = 'ACKNOWLEDGED'
                WHERE event_id = ?
                AND state = 'IN_FLIGHT'
            """, (event_id,))

            if cursor.rowcount != 1:

                raise RuntimeError(
                    "Invalid acknowledgement"
                )

    def recover(self):

        # Safe only when the previous worker
        # is confirmed to have terminated.
        with self.connection() as conn:

            cursor = conn.execute("""
                UPDATE queue
                SET state = 'PENDING'
                WHERE state = 'IN_FLIGHT'
            """)

            return cursor.rowcount

    def inspect(self):

        with self.connection() as conn:

            rows = conn.execute("""
                SELECT
                    event_id,
                    state,
                    attempts,
                    payload
                FROM queue
                ORDER BY rowid
            """).fetchall()

            return [dict(row) for row in rows]
