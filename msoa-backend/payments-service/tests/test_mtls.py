"""Tests Q9/Q10 (Lab 9, Probleme 3) : passerelle mTLS du remboursement.

Le handshake TLS est teste de bout en bout par test-mtls.sh (curl avec/sans
certificat). Ici on teste la decision d'autorisation et le forwarding HTTP.
"""
import httpx

import mtls_server as gw


def _cert(cn):
    # Meme forme que ssl.getpeercert()["subject"] : ((('commonName', cn),),)
    return {"subject": ((('commonName', cn),),)}


def test_orders_certificate_is_allowed():
    assert gw.common_name(_cert("orders-service")) == "orders-service"
    assert gw.is_allowed(_cert("orders-service")) is True


def test_other_cn_is_refused():
    # Certificat signe par la CA mais mauvais CN : 403.
    assert gw.is_allowed(_cert("shipping-service")) is False
    assert gw.is_allowed(_cert("payments-service")) is False
    assert gw.is_allowed(None) is False


def test_forward_refund_sends_internal_token(monkeypatch):
    seen = {}

    class Resp:
        status_code = 200

        def json(self):
            return {"orderId": "ORD-1", "status": "REFUNDED"}

    def fake_post(url, headers=None, timeout=None):
        seen["url"] = url
        seen["headers"] = headers
        return Resp()

    monkeypatch.setattr(gw, "INTERNAL_TOKEN", "secret-interne")
    monkeypatch.setattr(gw.httpx, "post", fake_post)
    status, body = gw.forward_refund("ORD-1")
    assert status == 200 and body["status"] == "REFUNDED"
    assert seen["headers"] == {"X-Internal-Token": "secret-interne"}
    assert seen["url"].endswith("/api/payments/order/ORD-1/refund")


def test_forward_refund_without_token_is_503(monkeypatch):
    monkeypatch.setattr(gw, "INTERNAL_TOKEN", "")
    status, body = gw.forward_refund("ORD-1")
    assert status == 503
    assert "Internal token" in body["message"]


def test_forward_refund_payments_down_is_503(monkeypatch):
    def fake_post(*args, **kwargs):
        raise httpx.RequestError("down")

    monkeypatch.setattr(gw, "INTERNAL_TOKEN", "secret-interne")
    monkeypatch.setattr(gw.httpx, "post", fake_post)
    status, body = gw.forward_refund("ORD-1")
    assert status == 503
    assert body["message"] == "Payments service unavailable."


def test_forward_refund_forwards_404(monkeypatch):
    class Resp:
        status_code = 404

        def json(self):
            return {"message": "No payment to refund."}

    monkeypatch.setattr(gw, "INTERNAL_TOKEN", "secret-interne")
    monkeypatch.setattr(gw.httpx, "post", lambda *a, **k: Resp())
    status, body = gw.forward_refund("ORD-inconnu")
    assert status == 404
    assert body["message"] == "No payment to refund."
