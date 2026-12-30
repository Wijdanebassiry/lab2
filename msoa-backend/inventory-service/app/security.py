"""Dependance FastAPI : 401 = identite non prouvee, 403 = permission insuffisante."""
from fastapi import Header, HTTPException

from .jwtcore import AuthError, authorize


def require(*roles: str, scope: str | None = None):
    def dependency(authorization: str | None = Header(None)) -> dict:
        try:
            return authorize(authorization, roles, scope)
        except AuthError as exc:
            raise HTTPException(exc.status, exc.message)

    return dependency
