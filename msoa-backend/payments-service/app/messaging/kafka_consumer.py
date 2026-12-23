"""Choregraphie de la saga (Lab 8, Q11) - cote Payments.

Principe de la choregraphie : aucun orchestrateur. Chaque service ecoute les
evenements des autres et reagit seul.

Ici, Payments ecoute le topic `orders.events` :
  - `OrderCancelled` : Orders a annule une commande. Si un paiement SUCCESS
    existe pour cette commande, Payments le rembourse (transaction
    compensatoire) et passe le paiement a REFUNDED.
  - les autres evenements sont ignores.

Regles :
  - idempotent : un paiement deja REFUNDED (ou FAILED) n'est jamais rembourse
    deux fois ; un doublon de message ne change rien ;
  - l'offset Kafka n'est valide (commit) qu'apres le traitement ;
  - si Kafka est arrete, le service reste en vie et se reconnecte ;
  - KAFKA_ENABLED=false desactive le consommateur (tests locaux).
"""
import asyncio
import json
import logging
import os

log = logging.getLogger("payments.saga")

ORDERS_TOPIC = os.getenv("KAFKA_ORDERS_TOPIC", "orders.events")
GROUP_ID = os.getenv("PAYMENTS_SAGA_GROUP", "payments-saga")


def handle_order_cancelled(db, gateway, order_id: str, events=None) -> str:
    """Compensation : rembourse le paiement SUCCESS d'une commande annulee."""
    from ..models import Payment

    payment = (db.query(Payment)
                 .filter_by(order_id=order_id, status="SUCCESS")
                 .order_by(Payment.created_at.desc())
                 .first())
    if payment is None:
        log.info("OrderCancelled %s : aucun paiement SUCCESS, rien a rembourser", order_id)
        return "ignored"

    try:
        gateway.refund(payment.gateway_ref, payment.amount)
    except Exception as exc:
        db.rollback()
        log.warning("Remboursement impossible pour %s : %s", order_id, exc)
        return "retry"

    payment.status = "REFUNDED"
    payment.failure_reason = "order_cancelled"
    db.commit()
    log.info("OrderCancelled %s : paiement %s rembourse (REFUNDED)", order_id, payment.id)
    # Evenement pour le dashboard (Q13/Q14) : une panne de Kafka ne bloque rien.
    if events is not None:
        try:
            events.publish_payment_refunded(order_id, payment.id, payment.amount, "order_cancelled")
        except Exception as exc:
            log.warning("PaymentRefunded non publie pour %s : %s", order_id, exc)
    return "refunded"


class PaymentsEventConsumer:
    def __init__(self, bootstrap=None, topic=None, group=None, enabled=None,
                 session_factory=None, gateway=None, events=None):
        self.bootstrap = bootstrap or os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
        self.topic = topic or ORDERS_TOPIC
        self.group = group or GROUP_ID
        self.enabled = enabled if enabled is not None else \
            os.getenv("KAFKA_ENABLED", "true").lower() != "false"
        self._session_factory = session_factory
        self._gateway = gateway
        self._events = events
        self.connected = False
        self.stats = {"refunded": 0, "ignored": 0, "rejected": 0, "retry": 0}
        self._task = None

    # -- Dependances par defaut (import tardif pour eviter un cycle) ---------
    @property
    def session_factory(self):
        if self._session_factory is None:
            from ..database import SessionLocal
            self._session_factory = SessionLocal
        return self._session_factory

    @property
    def gateway(self):
        if self._gateway is None:
            from .. import routes
            self._gateway = routes.gateway
        return self._gateway

    @property
    def events(self):
        if self._events is None:
            from .. import routes
            self._events = routes.events
        return self._events

    # -- Traitement d'un message (testable sans Kafka) ------------------------
    def process(self, raw) -> str:
        try:
            envelope = json.loads(raw)
            event_type = envelope["eventType"]
            data = envelope["data"]
        except (ValueError, TypeError, KeyError):
            self.stats["rejected"] += 1
            log.warning("Message ignore : enveloppe invalide")
            return "rejected"

        if event_type != "OrderCancelled":
            return "ignored"

        order_id = data.get("orderId") if isinstance(data, dict) else None
        if not order_id:
            self.stats["rejected"] += 1
            return "rejected"

        db = self.session_factory()
        try:
            result = handle_order_cancelled(db, self.gateway, order_id, self.events)
        finally:
            db.close()
        self.stats[result] = self.stats.get(result, 0) + 1
        return result

    # -- Boucle Kafka ---------------------------------------------------------
    def start(self) -> None:
        if self.enabled and self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    async def _run(self) -> None:
        from aiokafka import AIOKafkaConsumer   # import tardif
        while True:
            consumer = AIOKafkaConsumer(
                self.topic, bootstrap_servers=self.bootstrap, group_id=self.group,
                auto_offset_reset="earliest", enable_auto_commit=False,
                client_id="payments-service")
            try:
                await consumer.start()
                self.connected = True
                log.info("Kafka consomme %s (groupe %s)", self.topic, self.group)
                while True:
                    batches = await consumer.getmany(timeout_ms=1000)
                    for _tp, messages in batches.items():
                        for m in messages:
                            result = self.process(m.value)
                            if result != "retry":
                                await consumer.commit()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("Kafka indisponible : %s (nouvel essai dans 3 s)", exc)
            finally:
                self.connected = False
                try:
                    await consumer.stop()
                except Exception:
                    pass
            await asyncio.sleep(3)


consumer = PaymentsEventConsumer()
