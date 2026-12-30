"""Verification locale des JWT emis par Auth (Lab 9, Probleme 2)
et des jetons OAuth 2.0 emis par le serveur d'autorisation Payments
(client credentials, Probleme 4).

Payments verifie lui-meme le jeton avec la cle publique RS256 d'Auth.
Aucun appel a Auth n'est fait pour chaque requete.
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

# Jeton OAuth 2.0 du comptable externe (client credentials)
OAUTH_ALGORITHM = "HS256"
OAUTH_ISSUER = "msoa-oauth"
OAUTH_SCOPE_READ = "payments:read"
OAUTH_SIGNING_SECRET = os.getenv("OAUTH_SIGNING_SECRET",
                                 "change-me-oauth-signing-secret-32-bytes")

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


def _decode_auth(token: str) -> dict:
    return jwt.decode(
        token,
        _public_key(),
        algorithms=[ALGORITHM],
        issuer=ISSUER,
        audience=AUDIENCE,
        options={"require": ["exp", "iat", "sub", "iss", "aud"]},
    )


def _decode_oauth(token: str) -> dict:
    return jwt.decode(
        token,
        OAUTH_SIGNING_SECRET,
        algorithms=[OAUTH_ALGORITHM],
        issuer=OAUTH_ISSUER,
        audience=AUDIENCE,
        options={"require": ["exp", "iat", "sub", "iss", "aud", "scope"]},
    )


def decode_token(token: str) -> dict:
    """Accepte un jeton utilisateur Auth (RS256) ou un jeton client OAuth."""
    try:
        return _decode_auth(token)
    except HTTPException:
        # Cle publique Auth non configuree (ex. test local OAuth seulement) :
        # on essaie le jeton client OAuth.
        pass
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token expired.")
    except jwt.InvalidTokenError:
        pass
    try:
        return _decode_oauth(token)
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
