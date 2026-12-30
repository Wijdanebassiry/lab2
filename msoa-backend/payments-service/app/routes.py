import hmac
import os
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from .database import get_db
from .models import Payment
from .schemas import PaymentRequest, PaymentResponse
from .gateway.simulated import SimulatedGateway
from .clients.orders_client import OrdersClient
from .messaging import kafka_events
from . import service
from .messaging import kafka_events, rabbit
from .security import current_user, require_admin,require_read_access

router = APIRouter(prefix="/api/payments")
gateway, orders = SimulatedGateway(), OrdersClient()
events = kafka_events.publisher
shipment_events = rabbit.publisher

@router.get("", response_model=list[PaymentResponse])
def list_all(db: Session = Depends(get_db), claims: dict = Depends(require_read_access)):
    return db.query(Payment).all()

@router.get("/order/{order_id}", response_model=PaymentResponse)
def by_order(order_id: str, db: Session = Depends(get_db),
             claims: dict = Depends(require_read_access)):
    p = (db.query(Payment).filter_by(order_id=order_id)
           .order_by(Payment.created_at.desc()).first())
    if not p:
        raise HTTPException(404, "Payment not found.")
    return p

@router.post("", response_model=PaymentResponse, status_code=201,
             responses={402: {"description": "Payment declined"},
                        404: {"description": "Order not found"},
                        409: {"description": "Order not awaiting payment"},
                        503: {"description": "Provider or Orders unavailable"}})
def create(data: PaymentRequest, db: Session = Depends(get_db),
           authorization: str | None = Header(None),
           claims: dict = Depends(current_user)):
    return service.process_payment(
        db, gateway, orders, data.orderId,
        data.method.value, authorization,
        events, shipment_events
    )

@router.post("/order/{order_id}/refund", response_model=PaymentResponse)
def refund(order_id: str, db: Session = Depends(get_db),
           x_internal_token: str | None = Header(None)):
    expected = os.getenv("INTERNAL_TOKEN")
    if not expected or not x_internal_token or not hmac.compare_digest(
            x_internal_token.encode(), expected.encode()):
        raise HTTPException(403, "Internal endpoint.")
    return service.refund_order_payment(db, gateway, order_id, events)