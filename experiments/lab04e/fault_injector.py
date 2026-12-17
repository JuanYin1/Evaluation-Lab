
from contextlib import contextmanager

import httpx


class NetworkFaultInjector:

    def __init__(
        self,
        base_url="http://127.0.0.1:8474",
    ):
        self.base_url = base_url

    @contextmanager
    def latency(
        self,
        proxy,
        milliseconds,
        stream="downstream",
    ):

        name = "lab04e-latency"

        endpoint = (
            f"{self.base_url}"
            f"/proxies/{proxy}/toxics"
        )

        with httpx.Client(timeout=5) as client:

            response = client.post(
                endpoint,
                json={
                    "name": name,
                    "type": "latency",
                    "stream": stream,
                    "toxicity": 1.0,
                    "attributes": {
                        "latency": milliseconds,
                        "jitter": 0,
                    },
                },
            )

            response.raise_for_status()

            print(
                f"Injected latency: {milliseconds}ms"
            )

            try:

                yield

            finally:

                response = client.delete(
                    f"{endpoint}/{name}"
                )

                response.raise_for_status()

                print("Network fault removed")
