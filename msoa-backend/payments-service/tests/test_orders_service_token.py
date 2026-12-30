"""Lab 9 : paiement par un CUSTOMER -> commande PAID.

Orders n'accepte plus le jeton du CUSTOMER pour PATCH /status (PAID).
Payments obtient aupres d'Auth un jeton client_credentials avec le scope
orders:pay, puis l'envoie a Orders pour passer la commande a PAID.
"""
import time

import httpx
import jwt as pyjwt
import pytest
from fastapi.testclient import TestClient

from app import routes
from app.clients import orders_client, service_token
from app.clients.orders_client import OrdersClient
from app.clients.service_token import ServiceTokenProvider
from app.main import app
from conftest import PUBLIC_PEM, auth_header

SCOPE = "orders:pay"


def service_jwt(scope=SCOPE, exp_delta=600):
    now = int(time.time())
    return pyjwt.encode({
        "sub": "payments-service", "client_id": "payments-service",
        "scope": scope, "token_type": "access", "iss": "msoa-auth",
        "aud": "msoa-api", "iat": now, "exp": now + exp_delta, "jti": "svc-jti",
    }, __import__("conftest").PRIVATE_PEM, algorithm="RS256")


def decode(header):
    assert header and header.startswith("Bearer "), header
    return pyjwt.decode(header.split(" ", 1)[1], PUBLIC_PEM, algorithms=["RS256"],
                        issuer="msoa-auth", audience="msoa-api")


class FakeOrdersAPI:
    """Reproduit les regles d'Orders apres le changement Lab 9."""

    def __init__(self):
        self.order = {"id": "o1", "userId": "user-1", "total": 100.0,
                      "status": "PENDING_PAYMENT"}
        self.get_claims = None
        self.patch_claims = None

    def _response(self, status, body):
        return httpx.Response(status, json=body,
                              request=httpx.Request("GET", "http://orders.test"))

    def get(self, url, headers=None, timeout=None):
        claims = decode((headers or {}).get("Authorization"))
        self.get_claims = claims
        owner = self.order["userId"] == claims.get("user_id") or claims.get("role") == "ADMIN"
        if not owner:
            return self._response(403, {"message": "Forbidden"})
        return self._response(200, self.order)

    def patch(self, url, headers=None, json=None, timeout=None):
        claims = decode((headers or {}).get("Authorization"))
        self.patch_claims = claims
        scopes = str(claims.get("scope", "")).split()
        if claims.get("role") != "ADMIN" and SCOPE not in scopes:
            return self._response(403, {"message": "Insufficient permissions."})
        self.order["status"] = json["status"]
        return self._response(200, self.order)


@pytest.fixture
def clean_db():
    from app.database import SessionLocal
    from app.models import Payment
    db = SessionLocal()
    db.query(Payment).delete()
    db.commit()
    db.close()


def setup(monkeypatch, provider, auth_calls=None, auth_down=False, auth_status=200):
    api = FakeOrdersAPI()
    calls = auth_calls if auth_calls is not None else []

    def fake_post(url, data=None, timeout=None, **kwargs):
        calls.append({"url": url, **data})
        if auth_down:
            raise httpx.ConnectError("Auth down")
        if auth_status != 200:
            return httpx.Response(auth_status, json={"error": "invalid_client"},
                                  request=httpx.Request("POST", url))
        return httpx.Response(200, json={
            "access_token": service_jwt(data.get("scope", "")),
            "token_type": "Bearer", "expires_in": 900, "scope": data.get("scope", ""),
        }, request=httpx.Request("POST", url))

    monkeypatch.setattr(service_token.httpx, "post", fake_post)
    monkeypatch.setattr(orders_client.httpx, "get", api.get)
    monkeypatch.setattr(orders_client.httpx, "patch", api.patch)
    monkeypatch.setattr(routes, "orders", OrdersClient(
        base_url="http://orders.test", service_tokens=provider))
    return api, calls


def test_customer_payment_marks_order_paid_with_service_token(monkeypatch, clean_db):
    provider = ServiceTokenProvider(client_id="payments-service",
                                    client_secret="s3cret")
    api, calls = setup(monkeypatch, provider)
    c = TestClient(app)

    r = c.post("/api/payments", json={"orderId": "o1", "method": "CARD"},
               headers=auth_header("CUSTOMER", "user-1"))

    assert r.status_code == 201
    assert r.json()["status"] == "SUCCESS"
    assert api.order["status"] == "PAID"
    # Auth : un seul appel client_credentials avec le scope orders:pay
    assert len(calls) == 1
    assert calls[0]["url"].endswith("/api/auth/oauth/token")
    assert calls[0]["grant_type"] == "client_credentials"
    assert calls[0]["client_id"] == "payments-service"
    assert calls[0]["client_secret"] == "s3cret"
    assert calls[0]["scope"] == "orders:pay"
    # Orders : GET avec le jeton du client, PATCH avec le jeton de service
    assert api.get_claims["role"] == "CUSTOMER"
    assert api.patch_claims["client_id"] == "payments-service"
    assert api.patch_claims["scope"] == "orders:pay"
    # Le jeton de service n'est pas un jeton utilisateur
    assert "role" not in api.patch_claims


def test_customer_token_alone_cannot_mark_paid(monkeypatch, clean_db):
    # Sans client configure, Payments transmet le jeton du CUSTOMER : Orders refuse.
    provider = ServiceTokenProvider(client_id="payments-service", client_secret="")
    api, calls = setup(monkeypatch, provider)
    c = TestClient(app)

    r = c.post("/api/payments", json={"orderId": "o1"},
               headers=auth_header("CUSTOMER", "user-1"))

    assert r.status_code == 503
    assert r.json()["message"] == "Could not update order status."
    assert api.order["status"] == "PENDING_PAYMENT"
    assert calls == []
    p = c.get("/api/payments/order/o1", headers=auth_header("ADMIN"))
    assert p.json()["status"] == "REFUNDED"


def test_auth_unavailable_returns_503_and_refunds(monkeypatch, clean_db):
    provider = ServiceTokenProvider(client_id="payments-service",
                                    client_secret="s3cret")
    api, _ = setup(monkeypatch, provider, auth_down=True)
    c = TestClient(app)

    r = c.post("/api/payments", json={"orderId": "o1"},
               headers=auth_header("CUSTOMER", "user-1"))

    assert r.status_code == 503
    assert r.json()["message"] == "Authentication service unavailable."
    assert api.order["status"] == "PENDING_PAYMENT"
    p = c.get("/api/payments/order/o1", headers=auth_header("ADMIN"))
    assert p.json()["status"] == "REFUNDED"


def test_auth_rejects_client_returns_503(monkeypatch, clean_db):
    provider = ServiceTokenProvider(client_id="payments-service",
                                    client_secret="mauvais")
    api, _ = setup(monkeypatch, provider, auth_status=401)
    c = TestClient(app)
    r = c.post("/api/payments", json={"orderId": "o1"},
               headers=auth_header("CUSTOMER", "user-1"))
    assert r.status_code == 503
    assert r.json()["message"] == "Authentication service error."
    assert api.order["status"] == "PENDING_PAYMENT"


def test_service_token_is_cached_until_expiry(monkeypatch):
    calls = []

    def fake_post(url, data=None, timeout=None, **kwargs):
        calls.append(data)
        return httpx.Response(200, json={
            "access_token": service_jwt(), "token_type": "Bearer",
            "expires_in": 900, "scope": SCOPE,
        }, request=httpx.Request("POST", url))

    monkeypatch.setattr(service_token.httpx, "post", fake_post)
    provider = ServiceTokenProvider(client_id="payments-service",
                                    client_secret="s3cret")

    assert provider.get_token() == provider.get_token()
    assert len(calls) == 1

    provider._expires_at = time.time() - 1   # jeton expire
    provider.get_token()
    assert len(calls) == 2