"""Lab 9 : JWT, OAuth 2.0 client credentials et mTLS."""
import sys
import time
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Stock

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PRIVATE = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
PUBLIC = KEY.public_key().public_bytes(serialization.Encoding.PEM,
                                       serialization.PublicFormat.SubjectPublicKeyInfo)
URL = "/api/inventory/1"


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "public.pem").write_bytes(PUBLIC)
    monkeypatch.setenv("JWT_PUBLIC_KEY_FILE", str(tmp_path / "public.pem"))
    monkeypatch.setenv("INVENTORY_OAUTH_SIGNING_SECRET", "s" * 40)
    monkeypatch.setenv("OAUTH_INVENTORY_SECRET", "test-secret")
    engine = create_engine(f"sqlite:///{tmp_path / 's.db'}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False)
    Base.metadata.create_all(engine)
    with Session() as db:
        db.add(Stock(product_id="1", quantity=10))
        db.commit()

    def override():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


def bearer(role="ADMIN", ttl=900, aud="msoa-api"):
    now = int(time.time())
    token = jwt.encode({"sub": "1", "role": role, "iss": "msoa-auth", "aud": aud, "token_type": "access",
                        "iat": now, "exp": now + ttl}, PRIVATE, algorithm="RS256")
    return {"Authorization": f"Bearer {token}"}


def partner(client, scope, secret="test-secret"):
    return client.post("/oauth/token", data={"grant_type": "client_credentials", "scope": scope,
                                             "client_id": "inventory-partner", "client_secret": secret})


def auth(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.mark.parametrize("headers,status", [
    ({}, 401), ({"Authorization": "Bearer abc"}, 401), (bearer(ttl=-60), 401),
    (bearer(aud="autre"), 401), (bearer("CUSTOMER"), 403), (bearer("ADMIN"), 200)])
def test_admin_route(client, headers, status):
    assert client.put(URL, json={"stock": 7}, headers=headers).status_code == status


def test_route_permissions(client):
    body = {"items": [{"productId": "1", "quantity": 1}]}
    assert client.get(URL).status_code == 200
    assert client.post("/api/inventory/check", json=body).status_code == 200
    assert client.get("/api/inventory").status_code == 401
    assert client.post("/api/inventory/reserve", json=body).status_code == 401
    assert client.put("/api/inventory/999", json={"stock": 1}, headers=bearer()).status_code == 404


def test_partner_scopes(client):
    read = auth(partner(client, "inventory:read"))
    write = auth(partner(client, "inventory:read inventory:write"))
    body = {"items": [{"productId": "1", "quantity": 1}]}
    assert client.get("/api/inventory", headers=read).status_code == 200
    assert client.put(URL, json={"stock": 5}, headers=read).status_code == 403
    assert client.put(URL, json={"stock": 5}, headers=write).json()["stock"] == 5
    assert client.post("/api/inventory/reserve", json=body, headers=write).status_code == 403


def test_bad_oauth_requests(client):
    assert partner(client, "inventory:read", "faux").status_code == 401
    assert partner(client, "payments:read").status_code == 400


def test_mtls(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from gen_certs import generate
    from mtls_check import run

    valid, none, rogue, shipping = run(generate(tmp_path))
    assert valid == "OK"
    assert none == rogue == "UNAVAILABLE"
    assert shipping == "PERMISSION_DENIED"
