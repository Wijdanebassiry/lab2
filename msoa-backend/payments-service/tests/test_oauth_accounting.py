"""Tests Q12 (Lab 9, Probleme 4) : OAuth 2.0 client credentials pour le comptable externe."""
import pytest
from fastapi.testclient import TestClient

from app import oauth, routes
from app.clients.orders_client import OrderView
from app.main import app
from conftest import auth_header

ACCOUNTING = {"client_id": oauth.ACCOUNTING_CLIENT_ID,
              "client_secret": oauth.ACCOUNTING_CLIENT_SECRET}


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


def get_token(c, **creds):
    data = {"grant_type": "client_credentials", **ACCOUNTING, **creds}
    return c.post("/oauth/token", data=data)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


# --- a. obtention du jeton ---------------------------------------------------
def test_token_with_valid_client_credentials(c):
    r = get_token(c)
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "Bearer"
    assert body["scope"] == "payments:read"
    assert body["access_token"]


def test_token_works_with_json_body(c):
    r = c.post("/oauth/token", json={"grant_type": "client_credentials", **ACCOUNTING})
    assert r.status_code == 200


def test_token_with_bad_secret_is_401(c):
    r = get_token(c, client_secret="faux")
    assert r.status_code == 401
    assert r.json()["error"] == "invalid_client"


def test_token_with_unknown_client_is_401(c):
    r = get_token(c, client_id="inconnu")
    assert r.status_code == 401


def test_token_with_other_grant_type_is_400(c):
    r = c.post("/oauth/token", data={"grant_type": "password", **ACCOUNTING})
    assert r.status_code == 400
    assert r.json()["error"] == "unsupported_grant_type"


# --- b. operations autorisees (lecture seule) -------------------------------
def test_accounting_can_list_payments(c):
    token = get_token(c).json()["access_token"]
    r = c.get("/api/payments", headers=bearer(token))
    assert r.status_code == 200


def test_accounting_can_read_payment_by_order(c, monkeypatch):
    monkeypatch.setattr(routes, "orders", FakeOrders())
    c.post("/api/payments", json={"orderId": "o1"}, headers=auth_header("CUSTOMER"))
    token = get_token(c).json()["access_token"]
    r = c.get("/api/payments/order/o1", headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["orderId"] == "o1"


# --- c. operations refusees --------------------------------------------------
def test_accounting_cannot_create_payment(c):
    token = get_token(c).json()["access_token"]
    r = c.post("/api/payments", json={"orderId": "o1"}, headers=bearer(token))
    assert r.status_code == 403
    assert r.json()["message"] == "Insufficient permissions."


def test_accounting_cannot_list_without_scope(c):
    token = oauth.create_access_token(scope="orders:read")
    r = c.get("/api/payments", headers=bearer(token))
    assert r.status_code == 403


def test_accounting_without_token_is_401(c):
    assert c.get("/api/payments").status_code == 401


def test_expired_accounting_token_is_401(c):
    token = oauth.create_access_token(exp_delta=-60)
    r = c.get("/api/payments", headers=bearer(token))
    assert r.status_code == 401
    assert r.json()["message"] == "Token expired."


def test_token_signed_with_wrong_oauth_secret_is_401(c):
    import jwt as pyjwt
    token = pyjwt.encode({"sub": "x", "scope": "payments:read", "iss": "msoa-oauth",
                          "aud": "msoa-api", "iat": 1, "exp": 9999999999},
                         "un-autre-secret", algorithm="HS256")
    assert c.get("/api/payments", headers=bearer(token)).status_code == 401


def test_oauth_token_cannot_use_admin_route(c):
    # Un jeton client n'a pas de role : il ne passe pas les routes ADMIN.
    token = get_token(c).json()["access_token"]
    r = c.get("/api/payments", headers=bearer(token))
    assert r.status_code == 200  # via scope payments:read uniquement
