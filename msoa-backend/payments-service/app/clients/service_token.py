"""Jeton de service OAuth 2.0 (client credentials) pour appeler Orders.

Lab 9 : Orders n'accepte plus le jeton du CUSTOMER pour passer une commande
a PAID. Payments obtient aupres d'Auth un jeton avec le scope orders:pay,
puis l'envoie a Orders pour PATCH /api/orders/{id}/status.
"""
import os
import threading
import time

import httpx
from fastapi import HTTPException

AUTH_URL = os.getenv("AUTH_URL", "http://localhost:8081")
TOKEN_PATH = "/api/auth/oauth/token"
CLIENT_ID = os.getenv("OAUTH_PAYMENTS_CLIENT_ID", "payments-service")
CLIENT_SECRET = os.getenv("OAUTH_PAYMENTS_CLIENT_SECRET", "")
SCOPE = os.getenv("PAYMENTS_ORDERS_SCOPE", "orders:pay")
TIMEOUT = 5.0


class ServiceTokenProvider:
    """Obtient et met en cache le jeton client_credentials (scope orders:pay)."""

    def __init__(self, auth_url=AUTH_URL, client_id=None, client_secret=None,
                 scope=None, timeout=TIMEOUT):
        self.auth_url = auth_url.rstrip("/")
        self.client_id = CLIENT_ID if client_id is None else client_id
        self.client_secret = CLIENT_SECRET if client_secret is None else client_secret
        self.scope = SCOPE if scope is None else scope
        self.timeout = timeout
        self._token = None
        self._expires_at = 0.0
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def get_token(self) -> str | None:
        """Retourne le jeton de service, ou None si le client n'est pas configure."""
        if not self.configured:
            return None
        with self._lock:
            if self._token and time.time() < self._expires_at - 30:
                return self._token
            token, expires_in = self._fetch()
            self._token = token
            self._expires_at = time.time() + expires_in
            return token

    def _fetch(self):
        try:
            r = httpx.post(
                f"{self.auth_url}{TOKEN_PATH}",
                data={"grant_type": "client_credentials",
                      "client_id": self.client_id,
                      "client_secret": self.client_secret,
                      "scope": self.scope},
                timeout=self.timeout,
            )
        except httpx.RequestError:
            raise HTTPException(503, "Authentication service unavailable.")
        if r.status_code != 200:
            raise HTTPException(503, "Authentication service error.")
        try:
            body = r.json()
            return body["access_token"], int(body.get("expires_in", 900))
        except (ValueError, KeyError, TypeError):
            raise HTTPException(503, "Authentication service error.")