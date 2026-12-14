
import argparse
import json
import uuid

from confluent_kafka import Producer


TOPIC = "lab04d-events"


def main(count):

    producer = Producer({
        "bootstrap.servers": "127.0.0.1:9092",
        "broker.address.family": "v4",

        "acks": "all",
        "enable.idempotence": True,
        "delivery.timeout.ms": 10000,
    })
    run_id = uuid.uuid4().hex
    results = []

    def on_delivery(error, message):

        if error is not None:

            results.append(False)

            print(
                "Delivery failed:",
                error,
                flush=True,
            )

            return

        results.append(True)

        print({
            "event_id": message.key().decode(),
            "partition": message.partition(),
            "offset": message.offset(),
            "status": "KAFKA_ACKNOWLEDGED",
        }, flush=True)

    for i in range(count):

        event_id = f"{run_id}:{i}"

        event = {
            "event_id": event_id,
            "run_id": run_id,
            "sequence": i,
            "operation": "agent.retrieve",
        }

        producer.produce(
            TOPIC,
            key=event_id.encode(),
            value=json.dumps(event).encode(),
            on_delivery=on_delivery,
        )

        producer.poll(0)

    remaining = producer.flush(15)

    print({
        "generated": count,
        "acknowledged": sum(results),
        "failed": results.count(False),
        "unresolved": remaining,
    })

    if remaining or results.count(False):
        raise SystemExit(1)


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--count",
        type=int,
        default=6,
    )

    args = parser.parse_args()

    if args.count < 1:
        parser.error("count must be positive")

    main(args.count)
