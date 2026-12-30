"""OAuth 2.0 client credentials pour le systeme d'inventaire tiers (Lab 9, Q12).

Provisoire : a retirer si Auth devient le serveur d'autorisation de l'equipe.

Le client echange son client_id / client_secret contre un jeton court, limite
aux scopes demandes. Il ne recoit jamais d'identifiant interne ni de role.
"""
import base64
import hmac
import os
import time
import uuid
from urllib.parse import parse_qs

import jwt
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .security import PARTNER_AUDIENCE, PARTNER_ISSUER, partner_secret

router = APIRouter(prefix="/oauth", tags=["oauth"])

TOKEN_TTL = int(os.getenv("OAUTH_TOKEN_TTL", "900"))  # 15 minutes
SCOPES = ("inventory:read", "inventory:write")


def _error(status: int, code: str):
    return JSONResponse(status_code=status, content={"error": code})


def _basic(header: str) -> tuple[str, str]:
    try:
        client_id, _, secret = base64.b64decode(header[6:]).decode().partition(":")
        return client_id, secret
    except ValueError:
        return "", ""


@router.post("/token")
async def token(request: Request):
    """Corps application/x-www-form-urlencoded (RFC 6749, section 4.4)."""
    data = {k: v[0] for k, v in parse_qs((await request.body()).decode("utf-8", "replace")).items()}
    if data.get("grant_type") != "client_credentials":
        return _error(400, "unsupported_grant_type")

    header = request.headers.get("authorization", "")
    if header.lower().startswith("basic "):
        client_id, secret = _basic(header)
    else:
        client_id, secret = data.get("client_id", ""), data.get("client_secret", "")

    expected_id = os.getenv("OAUTH_INVENTORY_CLIENT_ID", "inventory-partner")
    expected_secret = os.getenv("OAUTH_INVENTORY_SECRET", "")
    if not expected_secret:
        return _error(503, "temporarily_unavailable")
    ok_id = hmac.compare_digest(client_id.encode(), expected_id.encode())
    ok_secret = hmac.compare_digest(secret.encode(), expected_secret.encode())
    if not (ok_id and ok_secret):
        return _error(401, "invalid_client")

    requested = data.get("scope", " ".join(SCOPES)).split()
    if not requested or any(s not in SCOPES for s in requested):
        return _error(400, "invalid_scope")

    now = int(time.time())
    scope = " ".join(requested)
    access_token = jwt.encode(
        {"sub": client_id, "scope": scope, "iss": PARTNER_ISSUER, "aud": PARTNER_AUDIENCE,
         "iat": now, "exp": now + TOKEN_TTL, "jti": str(uuid.uuid4())},
        partner_secret(), algorithm="HS256",
    )
    return JSONResponse(
        {"access_token": access_token, "token_type": "Bearer", "expires_in": TOKEN_TTL, "scope": scope},
        headers={"Cache-Control": "no-store"},
    )
