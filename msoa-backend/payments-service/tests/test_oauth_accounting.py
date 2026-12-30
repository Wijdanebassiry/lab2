"""Tests Q12 (Lab 9, Probleme 4) : jeton OAuth du comptable externe.

Auth est le seul serveur d'autorisation : le comptable obtient aupres d'Auth
un jeton RS256 (client accounting-client, scope payments:read). Payments n'emet
plus de jeton OAuth : /oauth/token a ete supprime.
"""
import time

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import routes
from app.clients.orders_client import OrderView
from app.main import app
from conftest import PRIVATE_PEM, auth_header


def auth_oauth_token(scope="payments:read", exp_delta=900, key=None, **overrides):
    """Jeton client OAuth tel qu'Auth l'emet (meme format que accounts/oauth.py)."""
    now = int(time.time())
    claims = {
        "sub": "accounting-client",
        "client_id": "accounting-client",
        "scope": scope,
        "token_type": "access",
        "iss": "msoa-auth",
        "aud": "msoa-api",
        "iat": now,
        "exp": now + exp_delta,
        "jti": "test-oauth-jti",
    }
    claims.update(overrides)
    return pyjwt.encode(claims, key or PRIVATE_PEM, algorithm="RS256")


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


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


# --- a. Payments n'emet plus de jeton OAuth --------------------------------
def test_local_oauth_endpoint_is_removed(c):
    r = c.post("/oauth/token", data={"grant_type": "client_credentials",
                                     "client_id": "accounting-client",
                                     "client_secret": "change-me"})
    assert r.status_code == 404


# --- b. jeton OAuth emis par Auth : operations autorisees ------------------
def test_oauth_token_can_list_payments(c):
    r = c.get("/api/payments", headers=bearer(auth_oauth_token()))
    assert r.status_code == 200


def test_oauth_token_can_read_payment_by_order(c, monkeypatch):
    monkeypatch.setattr(routes, "orders", FakeOrders())
    c.post("/api/payments", json={"orderId": "o1"}, headers=auth_header("CUSTOMER"))
    r = c.get("/api/payments/order/o1", headers=bearer(auth_oauth_token()))
    assert r.status_code == 200
    assert r.json()["orderId"] == "o1"


# --- c. jeton OAuth emis par Auth : operations refusees ---------------------
def test_oauth_token_cannot_create_payment(c):
    r = c.post("/api/payments", json={"orderId": "o1"},
               headers=bearer(auth_oauth_token()))
    assert r.status_code == 403
    assert r.json()["message"] == "Insufficient permissions."


def test_oauth_token_without_scope_cannot_list_payments(c):
    r = c.get("/api/payments", headers=bearer(auth_oauth_token(scope="orders:pay")))
    assert r.status_code == 403
    assert r.json()["message"] == "Insufficient permissions."


def test_without_token_is_401(c):
    assert c.get("/api/payments").status_code == 401


# --- d. jetons refuses ------------------------------------------------------
def test_expired_oauth_token_is_401(c):
    r = c.get("/api/payments", headers=bearer(auth_oauth_token(exp_delta=-60)))
    assert r.status_code == 401
    assert r.json()["message"] == "Token expired."


def test_oauth_token_signed_with_other_key_is_401(c):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other_pem = other.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    r = c.get("/api/payments", headers=bearer(auth_oauth_token(key=other_pem)))
    assert r.status_code == 401
    assert r.json()["message"] == "Invalid token."


def test_hs256_oauth_token_is_refused(c):
    # Ancien jeton HS256 du serveur OAuth local : plus accepte.
    token = pyjwt.encode({"sub": "accounting-client", "scope": "payments:read",
                          "iss": "msoa-oauth", "aud": "msoa-api",
                          "iat": 1, "exp": 9999999999},
                         "change-me-oauth-signing-secret-32-bytes", algorithm="HS256")
    assert c.get("/api/payments", headers=bearer(token)).status_code == 401


def test_oauth_token_with_wrong_issuer_is_401(c):
    r = c.get("/api/payments", headers=bearer(auth_oauth_token(iss="msoa-oauth")))
    assert r.status_code == 401


# --- e. les jetons utilisateur Auth marchent toujours -----------------------
def test_admin_user_token_still_can_list_payments(c):
    assert c.get("/api/payments", headers=auth_header("ADMIN")).status_code == 200
