"""Dependance FastAPI : 401 = identite non prouvee, 403 = permission insuffisante.

Les jetons d'Auth (RS256) passent par jwtcore. Les jetons du systeme
d'inventaire partenaire (OAuth 2.0, app/oauth.py) sont signes en HS256 et ne
donnent que des scopes, jamais de role.
"""
import os

import jwt
from fastapi import Header, HTTPException

from .jwtcore import AuthError, authorize, is_allowed

PARTNER_ISSUER = "msoa-inventory-oauth"
PARTNER_AUDIENCE = "inventory-partner-api"


def partner_secret() -> str:
    secret = os.getenv("INVENTORY_OAUTH_SIGNING_SECRET", "")
    if len(secret) < 32:  # pas de secret par defaut dans le code
        raise HTTPException(503, "OAuth is not configured.")
    return secret


def _partner_claims(authorization: str | None) -> dict | None:
    """Claims d'un jeton partenaire valide, sinon None (jwtcore decide alors)."""
    secret = os.getenv("INVENTORY_OAUTH_SIGNING_SECRET", "")
    if len(secret) < 32 or not authorization or not authorization.startswith("Bearer "):
        return None
    try:
        return jwt.decode(
            authorization[7:].strip(), secret, algorithms=["HS256"],
            issuer=PARTNER_ISSUER, audience=PARTNER_AUDIENCE,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.InvalidTokenError:
        return None


def require(*roles: str, scope: str | None = None):
    def dependency(authorization: str | None = Header(None)) -> dict:
        partner = _partner_claims(authorization)
        if partner is not None:
            if not is_allowed(partner, (), scope):
                raise HTTPException(403, "Insufficient permissions.")
            return partner
        try:
            return authorize(authorization, roles, scope)
        except AuthError as exc:
            raise HTTPException(exc.status, exc.message)

    return dependency
