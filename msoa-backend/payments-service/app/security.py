"""Verification locale des jetons emis par Auth (Lab 9, Problemes 2 et 4).

Auth est le seul serveur d'autorisation. Payments n'emet plus de jeton : il
verifie lui-meme la signature RS256 avec la cle publique d'Auth, sans appel
a Auth pour chaque requete.

Deux types de jetons Auth sont acceptes :
  - jeton utilisateur : claim "role" (CUSTOMER ou ADMIN) ;
  - jeton client OAuth 2.0 (client_credentials) : claim "scope"
    (ex. payments:read), sans role.
"""
import os
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

ALGORITHM = "RS256"
ISSUER = os.getenv("AUTH_ISSUER", "msoa-auth")
AUDIENCE = os.getenv("AUTH_AUDIENCE", "msoa-api")
ROLES = ("CUSTOMER", "ADMIN")

# Scope OAuth 2.0 du comptable externe (jeton emis par Auth, client accounting-client)
OAUTH_SCOPE_READ = "payments:read"

_bearer = HTTPBearer(auto_error=False)


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(401, message, headers={"WWW-Authenticate": "Bearer"})


@lru_cache(maxsize=1)
def _public_key() -> str:
    path = os.getenv("AUTH_PUBLIC_KEY_PATH")
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                return f.read()
        except OSError:
            raise HTTPException(503, "Authentication key not available.")
    key = os.getenv("AUTH_PUBLIC_KEY")
    if not key:
        raise HTTPException(503, "Authentication key not configured.")
    return key.replace("\\n", "\n")


def decode_token(token: str) -> dict:
    """Verifie un jeton Auth (RS256) : utilisateur (role) ou client OAuth (scope)."""
    try:
        return jwt.decode(
            token,
            _public_key(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token expired.")
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid token.")


def _authenticated(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    if creds is None or not creds.credentials:
        raise _unauthorized("Token required.")
    return decode_token(creds.credentials)


def current_user(claims: dict = Depends(_authenticated)) -> dict:
    """Retourne les claims d'un jeton utilisateur valide (401 sinon, 403 si role inconnu).
    Refuse les jetons clients OAuth (pas de role)."""
    if claims.get("role") not in ROLES:
        raise HTTPException(403, "Insufficient permissions.")
    return claims


def require_admin(claims: dict = Depends(current_user)) -> dict:
    if claims.get("role") != "ADMIN":
        raise HTTPException(403, "Insufficient permissions.")
    return claims


def require_read_access(claims: dict = Depends(_authenticated)) -> dict:
    """Lecture des paiements : ADMIN (Auth) ou client OAuth avec le scope payments:read."""
    if claims.get("role") == "ADMIN":
        return claims
    scopes = str(claims.get("scope", "")).split()
    if OAUTH_SCOPE_READ in scopes:
        return claims
    raise HTTPException(403, "Insufficient permissions.")
