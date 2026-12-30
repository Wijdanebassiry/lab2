"""Publication des evenements Inventory dans Kafka (Lab 8, Q13).

Topic `inventory.events`, cle = productId, un evenement `StockChanged` par produit
modifie, avec la quantite ACTUELLE (le read model fait un simple upsert).
publish_stock() rend la main tout de suite et ne leve jamais : une panne de Kafka
ne fait jamais echouer une reservation.
"""
import json
import logging
import os
import queue
import threading
import time
import uuid
from datetime import datetime, timezone

log = logging.getLogger("inventory.events")

TOPIC = os.getenv("KAFKA_INVENTORY_TOPIC", "inventory.events")


def kafka_enabled() -> bool:
    return os.getenv("KAFKA_ENABLED", "true").lower() != "false"


def bootstrap() -> str:
    return os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")


def stock_envelope(product_id: str, stock: int, reason: str) -> dict:
    return {
        "eventId": str(uuid.uuid4()),
        "eventType": "StockChanged",
        "version": 1,
        "occurredAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "source": "inventory",
        "data": {"productId": product_id, "stock": stock, "reason": reason},
    }


class Publisher:
    """File en memoire videe par un thread. Limite : les evenements non envoyes
    sont perdus si le service s'arrete (un outbox en base le corrigerait)."""

    def __init__(self):
        self._queue: queue.Queue = queue.Queue(maxsize=1000)
        self._thread = None
        self._lock = threading.Lock()

    def publish_stock(self, product_id: str, stock: int, reason: str) -> None:
        if not kafka_enabled():
            return
        try:
            self._queue.put_nowait(stock_envelope(product_id, stock, reason))
        except queue.Full:
            log.error("File pleine, evenement StockChanged perdu (produit %s)", product_id)
            return
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="kafka-producer")
                self._thread.start()

    def _run(self) -> None:
        from kafka import KafkaProducer

        producer = None
        while True:
            envelope = self._queue.get()
            while True:
                try:
                    if producer is None:
                        producer = KafkaProducer(bootstrap_servers=bootstrap(), acks="all")
                    producer.send(
                        TOPIC,
                        key=envelope["data"]["productId"].encode(),
                        value=json.dumps(envelope).encode(),
                    ).get(timeout=10)
                    break
                except Exception as exc:  # on reessaie, dans l'ordre
                    log.warning("Kafka indisponible : %s (nouvel essai dans 3 s)", exc)
                    time.sleep(3)


publisher = Publisher()
