import gzip
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.proxy import forward

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]
ADDRESS = "http://catalog:8082"


@pytest.fixture
def make_client():
    """Passerelle minimale : tout chemin est transmis par forward() a un faux service (MockTransport)."""
    opened = []

    def factory(handler, address=ADDRESS):
        @asynccontextmanager
        async def lifespan(app):
            app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            yield
            await app.state.client.aclose()

        app = FastAPI(lifespan=lifespan)

        @app.api_route("/{full_path:path}", methods=METHODS)
        async def proxy(request: Request, full_path: str):
            return await forward(request, "catalog-service", address, request.app.state.client)

        client = TestClient(app)
        client.__enter__()
        opened.append(client)
        return client

    yield factory
    for client in opened:
        client.__exit__(None, None, None)


# ---------- ce qui est transmis au service ----------


def test_method_body_query_and_authorization_are_kept(make_client):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    client = make_client(handler)
    client.post(
        "/api/orders/42?x=1&y=a%20b",
        content=b'{"item": 1}',
        headers={"Authorization": "Bearer abc", "Content-Type": "application/json"},
    )

    sent = seen[0]
    assert sent.method == "POST"
    assert sent.url.path == "/api/orders/42"
    assert sent.url.query == b"x=1&y=a%20b"
    assert sent.content == b'{"item": 1}'
    assert sent.headers["authorization"] == "Bearer abc"
    assert sent.headers["content-type"] == "application/json"


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE"])
def test_every_method_is_kept(make_client, method):
    seen = []

    def handler(request):
        seen.append(request.method)
        return httpx.Response(200)

    client = make_client(handler)
    client.request(method, "/products")
    assert seen == [method]


def test_connection_headers_and_host_are_removed(make_client):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)

    client = make_client(handler)
    client.get(
        "/products",
        headers={"Connection": "X-Custom", "X-Custom": "1", "Keep-Alive": "timeout=5", "TE": "trailers"},
    )

    sent = seen[0]
    assert "keep-alive" not in sent.headers
    assert "te" not in sent.headers
    assert "x-custom" not in sent.headers  # cite dans Connection
    assert sent.headers["host"] == "catalog:8082"  # pas le host du client ("testserver")


def test_x_forwarded_headers_and_request_id_are_added(make_client):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)

    client = make_client(handler)
    client.get("/products")

    sent = seen[0]
    assert sent.headers["x-forwarded-proto"] == "http"
    assert sent.headers["x-forwarded-host"] == "testserver"
    assert sent.headers["x-forwarded-for"]
    assert sent.headers["x-request-id"]


def test_existing_forwarded_for_is_extended_and_request_id_is_kept(make_client):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)

    client = make_client(handler)
    client.get("/products", headers={"X-Forwarded-For": "10.0.0.1", "X-Request-Id": "req-123"})

    sent = seen[0]
    assert sent.headers["x-forwarded-for"].startswith("10.0.0.1, ")
    assert sent.headers["x-request-id"] == "req-123"


def test_trailing_slash_of_the_address_is_not_doubled(make_client):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200)

    client = make_client(handler, address="http://catalog:8082/")
    client.get("/products/1")
    assert seen == ["http://catalog:8082/products/1"]


# ---------- ce qui est renvoye au client ----------


@pytest.mark.parametrize(
    "status, payload",
    [
        (201, {"id": "order-1"}),
        (404, {"message": "Product not found."}),
        (409, {"message": "Insufficient stock."}),
    ],
)
def test_status_and_body_are_returned_unchanged(make_client, status, payload):
    client = make_client(lambda request: httpx.Response(status, json=payload))
    response = client.get("/products/1")
    assert response.status_code == status
    assert response.json() == payload


def test_empty_response_204(make_client):
    client = make_client(lambda request: httpx.Response(204))
    response = client.delete("/api/orders/1")
    assert response.status_code == 204
    assert response.content == b""


def test_response_headers_are_kept_and_cookies_are_not_merged(make_client):
    def handler(request):
        return httpx.Response(
            200,
            content=b"hello",
            headers=[
                ("set-cookie", "a=1"),
                ("set-cookie", "b=2"),
                ("x-service", "catalog"),
                ("content-length", "999"),
                ("transfer-encoding", "chunked"),
            ],
        )

    client = make_client(handler)
    response = client.get("/products")

    assert response.headers.get_list("set-cookie") == ["a=1", "b=2"]
    assert response.headers["x-service"] == "catalog"
    assert response.headers["content-length"] == "5"  # recalcule, pas "999"
    assert "transfer-encoding" not in response.headers


def test_compressed_response_is_sent_decoded_without_content_encoding(make_client):
    def handler(request):
        return httpx.Response(
            200,
            content=gzip.compress(b"hello gzip"),
            headers={"content-encoding": "gzip"},
        )

    client = make_client(handler)
    response = client.get("/products")
    assert response.content == b"hello gzip"
    assert "content-encoding" not in response.headers


def test_redirect_is_not_followed(make_client):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "/elsewhere"})

    client = make_client(handler)
    response = client.get("/products", follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["location"] == "/elsewhere"
    assert len(calls) == 1


# ---------- pannes du service ----------


def test_unreachable_service_returns_502(make_client):
    def handler(request):
        raise httpx.ConnectError("connection refused")

    client = make_client(handler)
    response = client.get("/products")
    assert response.status_code == 502
    assert "error" in response.json()


@pytest.mark.parametrize("error", [httpx.ConnectTimeout("slow"), httpx.ReadTimeout("slow")])
def test_timeout_returns_504(make_client, error):
    def handler(request):
        raise error

    client = make_client(handler)
    response = client.get("/products")
    assert response.status_code == 504
    assert "error" in response.json()