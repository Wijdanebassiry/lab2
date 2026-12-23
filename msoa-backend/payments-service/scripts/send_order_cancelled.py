"""Envoie un evenement OrderCancelled dans orders.events (test manuel Q11).

Usage (dans payments-service, venv active, Kafka demarre) :
    python scripts/send_order_cancelled.py <orderId>
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aiokafka import AIOKafkaProducer                 # noqa: E402
from app.messaging.kafka_events import build_envelope  # noqa: E402


async def main(order_id: str, bootstrap: str, topic: str) -> None:
    envelope = build_envelope("OrderCancelled",
                              {"orderId": order_id, "userId": "u1"},
                              source="orders")
    producer = AIOKafkaProducer(bootstrap_servers=bootstrap)
    await producer.start()
    try:
        await producer.send_and_wait(topic, value=json.dumps(envelope).encode("utf-8"),
                                     key=order_id.encode("utf-8"))
        print(f"OrderCancelled envoye sur {topic} pour {order_id}")
    finally:
        await producer.stop()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage : python scripts/send_order_cancelled.py <orderId>")
        raise SystemExit(1)
    asyncio.run(main(sys.argv[1],
                     os.getenv("KAFKA_BOOTSTRAP", "localhost:9092"),
                     os.getenv("KAFKA_ORDERS_TOPIC", "orders.events")))