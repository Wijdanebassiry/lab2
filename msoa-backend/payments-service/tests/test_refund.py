import pytest
from fastapi import HTTPException

from app import service
from app.database import Base, SessionLocal, engine
from app.gateway.simulated import SimulatedGateway
from app.models import Payment


@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    yield session
    session.query(Payment).filter(Payment.order_id.like("refund-%")).delete(synchronize_session=False)
    session.commit()
    session.close()


def test_refund_is_idempotent(db):
    db.add(Payment(id="refund-p1", order_id="refund-o1", amount=10.0, status="SUCCESS", method="CARD", gateway_ref="x"))
    db.commit()
    gateway = SimulatedGateway()
    assert service.refund_order_payment(db, gateway, "refund-o1").status == "REFUNDED"
    assert service.refund_order_payment(db, gateway, "refund-o1").status == "REFUNDED"


def test_refund_without_payment(db):
    with pytest.raises(HTTPException) as err:
        service.refund_order_payment(db, SimulatedGateway(), "refund-none")
    assert err.value.status_code == 404
