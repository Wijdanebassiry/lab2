"""OAuth 2.0 client credentials pour le comptable externe (Lab 9, Probleme 4, Q12).

Le systeme comptable externe obtient un jeton avec son client_id et son
client_secret, puis lit les paiements avec le scope payments:read.
Il n'a jamais de jeton utilisateur ni de role ADMIN.
"""
import hmac
import json
import os
import time
import uuid
from urllib.parse import parse_qs

import jwt
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .security import AUDIENCE, OAUTH_ALGORITHM, OAUTH_ISSUER, OAUTH_SCOPE_READ

router = APIRouter(prefix="/oauth")

TOKEN_TTL = int(os.getenv("OAUTH_TOKEN_TTL", "900"))
ACCOUNTING_CLIENT_ID = os.getenv("OAUTH_ACCOUNTING_CLIENT_ID", "accounting-client")
ACCOUNTING_CLIENT_SECRET = os.getenv("OAUTH_ACCOUNTING_SECRET", "accounting-demo-secret")
SIGNING_SECRET = os.getenv("OAUTH_SIGNING_SECRET",
                          "change-me-oauth-signing-secret-32-bytes")


def create_access_token(client_id: str = ACCOUNTING_CLIENT_ID,
                        scope: str = OAUTH_SCOPE_READ,
                        exp_delta: int = TOKEN_TTL) -> str:
    now = int(time.time())
    claims = {
        "sub": client_id,
        "client_id": client_id,
        "scope": scope,
        "iss": OAUTH_ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + exp_delta,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, SIGNING_SECRET, algorithm=OAUTH_ALGORITHM)


async def _params(request: Request) -> dict:
    raw = (await request.body()).decode("utf-8")
    if "application/json" in request.headers.get("content-type", ""):
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            return {}
    return {k: v[0] for k, v in parse_qs(raw).items()}


@router.post("/token")
async def token(request: Request):
    data = await _params(request)

    if data.get("grant_type") != "client_credentials":
        return JSONResponse(status_code=400,
                            content={"error": "unsupported_grant_type"})

    client_id = data.get("client_id") or ""
    client_secret = data.get("client_secret") or ""
    if not client_id or not client_secret:
        return JSONResponse(status_code=400, content={"error": "invalid_request"})

    ok_id = hmac.compare_digest(client_id, ACCOUNTING_CLIENT_ID)
    ok_secret = hmac.compare_digest(client_secret, ACCOUNTING_CLIENT_SECRET)
    if not (ok_id and ok_secret):
        return JSONResponse(status_code=401, content={"error": "invalid_client"},
                            headers={"WWW-Authenticate": "Basic"})

    return {
        "access_token": create_access_token(client_id),
        "token_type": "Bearer",
        "expires_in": TOKEN_TTL,
        "scope": OAUTH_SCOPE_READ,
    }
