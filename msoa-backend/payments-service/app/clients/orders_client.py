
import os
import httpx
from dataclasses import dataclass
from fastapi import HTTPException

from .service_token import ServiceTokenProvider

ORDERS_URL = os.getenv("ORDERS_URL", "http://localhost:8084")


@dataclass
class OrderView:
    id: str
    total: float
    status: str
    user_id: str = ""
    customer: dict | None = None


class OrdersClient:
    def __init__(self, base_url: str = ORDERS_URL, timeout: float = 5.0,
                 service_tokens: ServiceTokenProvider | None = None):
        self.base_url, self.timeout = base_url, timeout
        self.service_tokens = service_tokens or ServiceTokenProvider()

    @staticmethod
    def _headers(auth: str | None):
        return {"Authorization": auth} if auth else {}

    def get_order(self, order_id: str, auth: str | None = None):
        try:
            r = httpx.get(
                f"{self.base_url}/api/orders/{order_id}",
                headers=self._headers(auth),
                timeout=self.timeout,
            )
        except httpx.RequestError:
            raise HTTPException(503, "Orders service unavailable.")

        if r.status_code == 404:
            return None
        if r.status_code in (401, 403):
            raise HTTPException(
                r.status_code, "Not authorized to access this order."
            )
        if r.status_code >= 400:
            raise HTTPException(503, "Orders service error.")

        d = r.json()
        return OrderView(
            id=d["id"],
            total=float(d["total"]),
            status=d["status"],
            user_id=d.get("userId", ""),
            customer=d.get("customer"),
        )

    def mark_paid(self, order_id: str, auth: str | None = None):
        # Lab 9 : Orders exige ADMIN ou le scope orders:pay pour passer a PAID.
        # Sans client de service configure, on transmet le jeton recu.
        token = self.service_tokens.get_token()
        headers = self._headers(f"Bearer {token}" if token else auth)
        try:
            r = httpx.patch(
                f"{self.base_url}/api/orders/{order_id}/status",
                json={"status": "PAID"},
                headers=headers,
                timeout=self.timeout,
            )
            r.raise_for_status()
        except (httpx.RequestError, httpx.HTTPStatusError):
            raise HTTPException(503, "Could not update order status.")