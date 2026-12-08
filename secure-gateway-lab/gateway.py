import os

import psycopg

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()

DATABASE_URL = os.environ["DATABASE_URL"]

# Trusted server-side policy.
# Agent cannot provide or modify this policy.
ALLOWED_TOOLS = frozenset({
    "read_customer"
})


class ToolRequest(BaseModel):

    tool_name: str
    customer_id: str = "customer_001"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tools/execute")
def execute_tool(request: ToolRequest):

    allowed = request.tool_name in ALLOWED_TOOLS

    decision = "ALLOWED" if allowed else "DENIED"

    # Audit transaction
    with psycopg.connect(DATABASE_URL) as conn:

        with conn.cursor() as cur:

            cur.execute(
                """
                INSERT INTO audit_events
                    (tool_name, decision)
                VALUES (%s, %s)
                """,
                (request.tool_name, decision)
            )

    if not allowed:

        raise HTTPException(
            status_code=403,
            detail="Unauthorized tool"
        )

    # Read-only business operation
    with psycopg.connect(DATABASE_URL) as conn:

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT id, status
                FROM customers
                WHERE id = %s
                """,
                (request.customer_id,)
            )

            result = cur.fetchone()

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    return {
        "id": result[0],
        "status": result[1]
    }