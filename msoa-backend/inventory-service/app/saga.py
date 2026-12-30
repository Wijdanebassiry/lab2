"""Saga en choregraphie (Lab 8, Q11) - cote Inventory.

Aucun orchestrateur : Inventory ecoute `orders.events` et reagit seul.
  - OrderCreated   : memorise les articles reserves (le stock a DEJA ete
                     decremente par l'appel gRPC Reserve), sans rien modifier.
  - OrderCancelled : transaction compensatoire, remet le stock de la commande.
L'evenement OrderCancelled ne contient pas les articles : d'ou la table
`reservations`. Elle rend aussi la compensation idempotente (un doublon ne
libere jamais deux fois). L'offset n'est valide qu'apres le traitement.
"""
import json
import logging
import os
import threading
import time

from sqlalchemy import update

from . import service
from .database import SessionLocal
from .events import bootstrap, kafka_enabled
from .models import Reservation

log = logging.getLogger("inventory.saga")

TOPIC = os.getenv("KAFKA_ORDERS_TOPIC", "orders.events")
GROUP_ID = os.getenv("INVENTORY_SAGA_GROUP", "inventory-saga")


def handle(raw, session_factory=SessionLocal) -> str:
    """Traite un message. Une erreur de base remonte : le message sera relu."""
    try:
        envelope = json.loads(raw)
        event_type = envelope["eventType"]
        if event_type not in ("OrderCreated", "OrderCancelled"):
            return "ignored"
        data = envelope["data"]
        order_id = str(data["orderId"])
        items = None
        if event_type == "OrderCreated":
            items: dict[str, int] = {}
            for it in data["items"]:
                pid, qty = str(it["productId"]), int(it["quantity"])
                if qty <= 0:
                    raise ValueError("quantity")
                items[pid] = items.get(pid, 0) + qty
    except (ValueError, TypeError, KeyError):
        log.warning("Message invalide ignore")
        return "rejected"

    with session_factory() as db:
        reservation = db.get(Reservation, order_id)
        if event_type == "OrderCreated":
            if reservation:
                return "ignored"
            db.add(Reservation(order_id=order_id, items=json.dumps(items), status="RESERVED"))
            db.commit()
            return "recorded"

        if reservation is None:
            log.warning("OrderCancelled %s : reservation inconnue, rien a liberer", order_id)
            return "ignored"
        # Passage RESERVED -> RELEASED et remise du stock dans la MEME transaction.
        claimed = db.execute(
            update(Reservation)
            .where(Reservation.order_id == order_id, Reservation.status == "RESERVED")
            .values(status="RELEASED")
        )
        if claimed.rowcount != 1:
            db.rollback()
            return "ignored"
        service.release(db, json.loads(reservation.items))  # fait le commit
        log.info("OrderCancelled %s : stock libere", order_id)
        return "released"


def _consume(stop: threading.Event) -> None:
    from kafka import KafkaConsumer, TopicPartition
    from kafka.structs import OffsetAndMetadata

    while not stop.is_set():
        consumer = None
        try:
            consumer = KafkaConsumer(
                TOPIC, bootstrap_servers=bootstrap(), group_id=GROUP_ID,
                auto_offset_reset="earliest", enable_auto_commit=False,
            )
            log.info("Saga : ecoute de %s", TOPIC)
            while not stop.is_set():
                for messages in consumer.poll(timeout_ms=1000).values():
                    for m in messages:
                        handle(m.value)
                        meta = OffsetAndMetadata(m.offset + 1, "", -1)
                        consumer.commit({TopicPartition(m.topic, m.partition): meta})
        except Exception as exc:
            # le consommateur est recree et repart du dernier offset valide
            log.warning("Saga interrompue : %s (nouvel essai dans 3 s)", exc)
            time.sleep(3)
        finally:
            if consumer is not None:
                consumer.close(autocommit=False)


def start_saga() -> threading.Event:
    stop = threading.Event()
    if kafka_enabled():
        threading.Thread(target=_consume, args=(stop,), daemon=True, name="saga").start()
    return stop
