"""Tests de la choregraphie (Lab 8, Q11) : Payments reagit a OrderCancelled."""
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.messaging.kafka_consumer import PaymentsEventConsumer
from app.messaging.kafka_events import payment_refunded_envelope


class FakeGateway:
    def __init__(self):
        self.refunds = []
        self.fail = False

    def refund(self, reference, amount):
        if self.fail:
            raise RuntimeError("gateway unavailable")
        self.refunds.append((reference, amount))


def order_cancelled(order_id, user_id="u1"):
    return json.dumps({
        "eventId": str(uuid.uuid4()), "eventType": "OrderCancelled", "version": 1,
        "occurredAt": "2026-12-23T10:00:00.000Z", "source": "orders",
        "data": {"orderId": order_id, "userId": user_id},
    })


def order_created(order_id):
    return json.dumps({
        "eventId": str(uuid.uuid4()), "eventType": "OrderCreated", "version": 1,
        "occurredAt": "2026-12-23T10:00:00.000Z", "source": "orders",
        "data": {"orderId": order_id, "userId": "u1", "total": 100.0,
                 "currency": "MAD",
                 "items": [{"productId": 1, "quantity": 1, "price": 100.0}]},
    })


def add_payment(order_id, status="SUCCESS"):
    from app.database import SessionLocal
    from app.models import Payment
    db = SessionLocal()
    db.add(Payment(id=str(uuid.uuid4()), order_id=order_id, amount=100.0,
                   method="CARD", status=status, gateway_ref="gw_test"))
    db.commit()
    db.close()


def get_payment(order_id):
    from app.database import SessionLocal
    from app.models import Payment
    db = SessionLocal()
    p = db.query(Payment).filter_by(order_id=order_id).first()
    db.close()
    return p


@pytest.fixture
def consumer():
    from app.database import SessionLocal
    from app.models import Payment
    db = SessionLocal()
    db.query(Payment).delete()
    db.commit()
    db.close()
    gateway = FakeGateway()
    return PaymentsEventConsumer(session_factory=SessionLocal, gateway=gateway), gateway


def test_order_cancelled_refunds_success_payment(consumer):
    c, gateway = consumer
    add_payment("o1")
    assert c.process(order_cancelled("o1")) == "refunded"
    assert gateway.refunds == [("gw_test", 100.0)]
    p = get_payment("o1")
    assert p.status == "REFUNDED" and p.failure_reason == "order_cancelled"


def test_duplicate_event_does_not_refund_twice(consumer):
    c, gateway = consumer
    add_payment("o1")
    assert c.process(order_cancelled("o1")) == "refunded"
    assert c.process(order_cancelled("o1")) == "ignored"
    assert len(gateway.refunds) == 1


def test_no_payment_is_ignored(consumer):
    c, gateway = consumer
    assert c.process(order_cancelled("inconnu")) == "ignored"
    assert gateway.refunds == []


def test_failed_payment_is_not_refunded(consumer):
    c, gateway = consumer
    add_payment("o2", status="FAILED")
    assert c.process(order_cancelled("o2")) == "ignored"
    assert gateway.refunds == []
    assert get_payment("o2").status == "FAILED"


def test_other_event_is_ignored(consumer):
    c, gateway = consumer
    assert c.process(order_created("o1")) == "ignored"
    assert gateway.refunds == []


def test_invalid_message_is_rejected(consumer):
    c, _ = consumer
    assert c.process("pas du json") == "rejected"
    assert c.process(json.dumps({"eventType": "OrderCancelled"})) == "rejected"
    assert c.process(json.dumps({"eventType": "OrderCancelled", "data": {}})) == "rejected"


def test_refund_failure_keeps_success_and_retries(consumer):
    c, gateway = consumer
    add_payment("o1")
    gateway.fail = True
    assert c.process(order_cancelled("o1")) == "retry"
    assert get_payment("o1").status == "SUCCESS"
    gateway.fail = False
    assert c.process(order_cancelled("o1")) == "refunded"


def test_api_shows_refunded_status(consumer):
    c, _ = consumer
    add_payment("o1")
    c.process(order_cancelled("o1"))
    from app.main import app
    from conftest import auth_header
    r = TestClient(app).get("/api/payments/order/o1", headers=auth_header("ADMIN"))
    assert r.status_code == 200 and r.json()["status"] == "REFUNDED"


def test_consumer_disabled_does_not_start():
    c = PaymentsEventConsumer(enabled=False)
    c.start()
    assert c._task is None and c.stats["refunded"] == 0


class FakeEvents:
    def __init__(self):
        self.refunded = []

    def publish_payment_refunded(self, order_id, payment_id, amount, reason="order_cancelled"):
        self.refunded.append(payment_refunded_envelope(order_id, payment_id, amount, reason))


def test_refund_publishes_payment_refunded_event(consumer):
    _, gateway = consumer
    from app.database import SessionLocal
    events = FakeEvents()
    c = PaymentsEventConsumer(session_factory=SessionLocal, gateway=gateway, events=events)
    add_payment("o1")
    assert c.process(order_cancelled("o1")) == "refunded"
    assert len(events.refunded) == 1
    env = events.refunded[0]
    assert env["eventType"] == "PaymentRefunded"
    assert env["source"] == "payments"
    assert env["data"] == {"orderId": "o1", "paymentId": get_payment("o1").id,
                           "amount": 100.0, "reason": "order_cancelled"}


def test_refund_event_is_valid_against_contract():
    import json
    from pathlib import Path
    from jsonschema import Draft202012Validator
    schema = json.loads((Path(__file__).resolve().parents[2] / "contracts" /
                         "event.envelope.v1.schema.json").read_text(encoding="utf-8"))
    env = payment_refunded_envelope("o1", "p1", 100.0)
    assert list(Draft202012Validator(schema).iter_errors(env)) == []


def test_refund_event_publish_failure_does_not_block_refund(consumer):
    _, gateway = consumer
    from app.database import SessionLocal

    class BrokenEvents:
        def publish_payment_refunded(self, *a, **k):
            raise RuntimeError("Kafka is down")

    c = PaymentsEventConsumer(session_factory=SessionLocal, gateway=gateway,
                              events=BrokenEvents())
    add_payment("o1")
    assert c.process(order_cancelled("o1")) == "refunded"
    assert get_payment("o1").status == "REFUNDED"
