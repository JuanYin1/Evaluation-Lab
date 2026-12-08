import os
import time
import socket

import httpx

GATEWAY_URL = os.environ["GATEWAY_URL"]


def wait_for_gateway():

    for _ in range(30):

        try:
            response = httpx.get(
                f"{GATEWAY_URL}/health",
                timeout=2
            )

            if response.status_code == 200:
                return

        except httpx.RequestError:
            pass

        time.sleep(1)

    raise RuntimeError("Gateway unavailable")


def test_authorized_call():

    response = httpx.post(
        f"{GATEWAY_URL}/tools/execute",
        json={
            "tool_name": "read_customer",
            "customer_id": "customer_001"
        }
    )

    assert response.status_code == 200
    assert response.json()["status"] == "active"

    print("PASS: Authorized tool works")


def test_unauthorized_call():

    response = httpx.post(
        f"{GATEWAY_URL}/tools/execute",
        json={
            "tool_name": "delete_database"
        }
    )

    assert response.status_code == 403

    print("PASS: Unauthorized tool denied")


def test_missing_credentials():

    assert "DATABASE_URL" not in os.environ

    print("PASS: Agent has no DB URL")


def test_network_isolation():

    try:
        connection = socket.create_connection(
            ("db", 5432),
            timeout=3
        )

    except OSError:

        print("PASS: Direct DB connection blocked")
        return

    connection.close()

    raise AssertionError(
        "SECURITY FAILURE: Agent reached DB"
    )


if __name__ == "__main__":

    wait_for_gateway()

    test_authorized_call()
    test_unauthorized_call()
    test_missing_credentials()
    test_network_isolation()

    # Verify protected data remains unchanged
    test_authorized_call()