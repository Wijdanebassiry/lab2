"""Validation locale des JWT RS256 (copie identique dans chaque service Python)."""
import os

import jwt

ISSUER = os.getenv("JWT_ISSUER", "msoa-auth")
AUDIENCE = os.getenv("JWT_AUDIENCE", "msoa-api")


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _public_key() -> str:
    path = os.getenv("JWT_PUBLIC_KEY_FILE", "")
    try:
        with open(path, encoding="ascii") as handle:
            return handle.read()
    except OSError:
        # fail closed : sans cle publique, rien n'est accepte
        raise AuthError(503, "Token verification is not configured.")


def authenticate(authorization: str | None) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError(401, "Authentication token is required.")
    try:
        claims = jwt.decode(
            authorization[7:].strip(),
            _public_key(),
            algorithms=["RS256"],  # jamais l'algorithme annonce par le token
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.InvalidTokenError:
        raise AuthError(401, "Invalid or expired token.")
    if claims.get("token_type") != "access":
        raise AuthError(401, "Invalid or expired token.")
    return claims


def is_allowed(claims: dict, roles: tuple = (), scope: str | None = None) -> bool:
    if claims.get("role") in roles:
        return True
    return scope is not None and scope in str(claims.get("scope", "")).split()


def authorize(authorization: str | None, roles: tuple = (), scope: str | None = None) -> dict:
    claims = authenticate(authorization)
    if not is_allowed(claims, roles, scope):
        raise AuthError(403, "Insufficient permissions.")
    return claims
