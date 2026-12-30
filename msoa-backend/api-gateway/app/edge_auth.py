"""Validation JWT a l'entree de la Gateway (Lab 9).

La Gateway transmet toujours Authorization au microservice, qui valide aussi
localement. Ce controle d'entree est actif seulement si
GATEWAY_EDGE_AUTH=true et si JWT_PUBLIC_KEY_FILE pointe vers la cle publique
d'Auth montee depuis la ConfigMap jwt-public-key.
"""
import os

import jwt
from fastapi.responses import JSONResponse

PUBLIC_PATHS = {
    "/health",
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/public-key",
    "/api/auth/oauth/token",
    "/oauth/token",
}


def _is_public(method: str, path: str) -> bool:
    if path in PUBLIC_PATHS or path.startswith("/registry/"):
        return True
    # Catalogue consultable sans compte; les ecritures restent protegees.
    return method == "GET" and (path == "/products" or path.startswith("/products/") or path == "/v2/products" or path.startswith("/v2/products/"))


def edge_auth_error(request):
    """Retourne une reponse 401 si le JWT d'entree est absent/invalide, sinon None."""
    if os.getenv("GATEWAY_EDGE_AUTH", "false").lower() != "true":
        return None
    if _is_public(request.method, request.url.path):
        return None

    key_file = os.getenv("JWT_PUBLIC_KEY_FILE", "/keys/public/jwt-public.pem")
    try:
        with open(key_file, encoding="utf-8") as fh:
            public_key = fh.read()
    except OSError:
        return JSONResponse({"error": "Gateway JWT public key unavailable"}, status_code=503)

    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return JSONResponse({"error": "Missing bearer token"}, status_code=401)
    token = auth[7:].strip()
    try:
        claims = jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            issuer="msoa-auth",
            audience="msoa-api",
        )
    except jwt.PyJWTError:
        return JSONResponse({"error": "Invalid or expired token"}, status_code=401)
    if claims.get("token_type") != "access":
        return JSONResponse({"error": "Invalid token type"}, status_code=401)
    return None
