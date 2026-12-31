"""OAuth 2.0 Client Credentials endpoint for partner systems.

Auth is the authorization server. Partner tokens are RS256 JWTs signed with
the same private key as user tokens, but they carry scopes instead of a role.
Client secrets are read from environment variables / Kubernetes Secrets and
are never stored in the repository.
"""

import base64
import hmac
import os
import time
import uuid

import jwt
from django.conf import settings
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

TOKEN_TTL = int(os.getenv("OAUTH_TOKEN_TTL", "900"))  # 15 minutes

# client_id -> (secret environment variable, allowed scopes)
CLIENTS = {
    os.getenv("OAUTH_INVENTORY_CLIENT_ID", "inventory-partner"): (
        "OAUTH_INVENTORY_CLIENT_SECRET",
        ("inventory:read", "inventory:write"),
    ),
    os.getenv("OAUTH_ACCOUNTING_CLIENT_ID", "accounting-client"): (
        "OAUTH_ACCOUNTING_CLIENT_SECRET",
        ("payments:read",),
    ),
    os.getenv("OAUTH_PAYMENTS_CLIENT_ID", "payments-service"): (
        "OAUTH_PAYMENTS_CLIENT_SECRET",
        ("orders:pay",),
    ),
    os.getenv("OAUTH_SUPPLIER_CLIENT_ID", "supplier-client"): (
        "OAUTH_SUPPLIER_CLIENT_SECRET",
        ("products:write",),
    ),
}

# client_id -> identifiant du fournisseur propriétaire (claim supplier_id)
SUPPLIER_IDS = {
    os.getenv("OAUTH_SUPPLIER_CLIENT_ID", "supplier-client"): os.getenv("OAUTH_SUPPLIER_ID", "supplier-1"),
}


def _error(code, error):
    return Response({"error": error}, status=code)


def _client_credentials(request):
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("basic "):
        try:
            decoded = base64.b64decode(auth[6:]).decode()
            client_id, _, secret = decoded.partition(":")
            return client_id, secret
        except Exception:
            return "", ""
    return (
        str(request.data.get("client_id", "")),
        str(request.data.get("client_secret", "")),
    )


class OAuthTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        if request.data.get("grant_type") != "client_credentials":
            return _error(status.HTTP_400_BAD_REQUEST, "unsupported_grant_type")

        client_id, secret = _client_credentials(request)
        client = CLIENTS.get(client_id)
        if client is None:
            return _error(status.HTTP_401_UNAUTHORIZED, "invalid_client")

        secret_env, allowed_scopes = client
        expected_secret = os.getenv(secret_env, "")
        if not expected_secret or not hmac.compare_digest(
            secret.encode(), expected_secret.encode()
        ):
            return _error(status.HTTP_401_UNAUTHORIZED, "invalid_client")

        requested = str(request.data.get("scope", " ".join(allowed_scopes))).split()
        if not requested or any(scope not in allowed_scopes for scope in requested):
            return _error(status.HTTP_400_BAD_REQUEST, "invalid_scope")

        signing_key = settings.SIMPLE_JWT.get("SIGNING_KEY")
        if not signing_key:
            return _error(status.HTTP_503_SERVICE_UNAVAILABLE, "signing_key_unavailable")

        now = int(time.time())
        scope = " ".join(requested)
        claims = {
            "sub": client_id,
            "client_id": client_id,
            "scope": scope,
            "token_type": "access",
            "iss": "msoa-auth",
            "aud": "msoa-api",
            "iat": now,
            "exp": now + TOKEN_TTL,
            "jti": str(uuid.uuid4()),
        }
        if client_id in SUPPLIER_IDS:
            claims["supplier_id"] = SUPPLIER_IDS[client_id]
        access_token = jwt.encode(claims, signing_key, algorithm="RS256")
        return Response(
            {
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": TOKEN_TTL,
                "scope": scope,
            }
        )
