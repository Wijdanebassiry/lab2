import os
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.requests import Request

from app.edge_auth import edge_auth_error


@pytest.fixture
def keys(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    path = tmp_path / "jwt-public.pem"
    path.write_text(public)
    monkeypatch.setenv("GATEWAY_EDGE_AUTH", "true")
    monkeypatch.setenv("JWT_PUBLIC_KEY_FILE", str(path))
    return private


def request(path="/api/orders", token=None, method="GET"):
    headers = []
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    return Request({"type": "http", "method": method, "path": path, "headers": headers})


def token(private, **overrides):
    now = int(time.time())
    claims = {"sub": "user-1", "role": "CUSTOMER", "token_type": "access", "iss": "msoa-auth", "aud": "msoa-api", "iat": now, "exp": now + 600}
    claims.update(overrides)
    return jwt.encode(claims, private, algorithm="RS256")


def test_public_login_and_catalog_get_pass(keys):
    assert edge_auth_error(request("/api/auth/login", method="POST")) is None
    assert edge_auth_error(request("/products")) is None


def test_missing_and_invalid_tokens_rejected(keys):
    assert edge_auth_error(request()).status_code == 401
    assert edge_auth_error(request(token="invalid")).status_code == 401


def test_valid_token_passes_and_wrong_type_rejected(keys):
    assert edge_auth_error(request(token=token(keys))) is None
    assert edge_auth_error(request(token=token(keys, token_type="refresh"))).status_code == 401
