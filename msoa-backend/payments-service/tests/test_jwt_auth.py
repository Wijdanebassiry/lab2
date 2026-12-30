"""Tests Q7 (Lab 9, Probleme 2) : protection JWT des endpoints Payments."""
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import routes
from app.clients.orders_client import OrderView
from app.main import app
from conftest import auth_header, make_token


@pytest.fixture
def c():
    from app.database import SessionLocal
    from app.models import Payment
    db = SessionLocal(); db.query(Payment).delete(); db.commit(); db.close()
    return TestClient(app)


class FakeOrders:
    def __init__(self):
        self.order = OrderView("o1", 100.0, "PENDING_PAYMENT")

    def get_order(self, oid, auth=None):
        return self.order if oid == "o1" else None

    def mark_paid(self, oid, auth=None):
        self.order.status = "PAID"


def test_health_is_public(c):
    assert c.get("/health").status_code == 200


# --- a. sans JWT ------------------------------------------------------------
def test_list_without_token_is_401(c):
    assert c.get("/api/payments").status_code == 401


def test_create_without_token_is_401(c):
    r = c.post("/api/payments", json={"orderId": "o1"})
    assert r.status_code == 401
    assert r.json()["message"] == "Token required."


# --- b. JWT invalide ou expire ---------------------------------------------
def test_invalid_token_is_401(c):
    r = c.get("/api/payments", headers={"Authorization": "Bearer pas-un-jwt"})
    assert r.status_code == 401
    assert r.json()["message"] == "Invalid token."


def test_token_signed_with_other_key_is_401(c):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    from cryptography.hazmat.primitives import serialization
    other_pem = other.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    token = make_token("ADMIN", key=other_pem)
    r = c.get("/api/payments", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_expired_token_is_401(c):
    token = make_token("ADMIN", exp_delta=-60)
    r = c.get("/api/payments", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.json()["message"] == "Token expired."


def test_wrong_issuer_or_audience_is_401(c):
    for claims in ({"iss": "autre"}, {"aud": "autre"}):
        token = make_token("ADMIN", **claims)
        r = c.get("/api/payments", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401


# --- c. JWT valide mais permissions insuffisantes ---------------------------
def test_customer_cannot_list_all_payments(c):
    r = c.get("/api/payments", headers=auth_header("CUSTOMER"))
    assert r.status_code == 403
    assert r.json()["message"] == "Insufficient permissions."


def test_customer_cannot_read_payment_by_order(c):
    r = c.get("/api/payments/order/o1", headers=auth_header("CUSTOMER"))
    assert r.status_code == 403


def test_unknown_role_is_403(c):
    r = c.get("/api/payments", headers=auth_header("GUEST"))
    assert r.status_code == 403


# --- d. JWT valide avec les bons droits -------------------------------------
def test_admin_can_list_payments(c):
    assert c.get("/api/payments", headers=auth_header("ADMIN")).status_code == 200


def test_customer_can_create_payment(c, monkeypatch):
    fake = FakeOrders()
    monkeypatch.setattr(routes, "orders", fake)
    r = c.post("/api/payments", json={"orderId": "o1", "method": "CARD"},
               headers=auth_header("CUSTOMER"))
    assert r.status_code == 201 and r.json()["status"] == "SUCCESS"


def test_admin_can_create_payment(c, monkeypatch):
    fake = FakeOrders()
    monkeypatch.setattr(routes, "orders", fake)
    r = c.post("/api/payments", json={"orderId": "o1", "method": "CARD"},
               headers=auth_header("ADMIN"))
    assert r.status_code == 201


def test_orders_refusal_is_forwarded(c, monkeypatch):
    class DeniedOrders:
        def get_order(self, oid, auth=None):
            raise HTTPException(403, "Not authorized to access this order.")

    monkeypatch.setattr(routes, "orders", DeniedOrders())
    r = c.post("/api/payments", json={"orderId": "o1"},
               headers=auth_header("CUSTOMER", "user-2"))
    assert r.status_code == 403