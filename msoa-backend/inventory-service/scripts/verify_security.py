"""Lab 9, Questions 7 et 12 : verifie les reponses d'un service Inventory lance.

Prerequis : python scripts/demo_keys.py, puis le service demarre avec
JWT_PUBLIC_KEY_FILE=demo-keys/public.pem et les variables OAuth (voir LAB9).
"""
import os
import time
from pathlib import Path

import httpx
import jwt

BASE = os.getenv("INVENTORY_URL", "http://localhost:8083")
PRIVATE = (Path(__file__).resolve().parents[1] / "demo-keys" / "private.pem").read_bytes()


def user_token(role, ttl=900):
    now = int(time.time())
    return jwt.encode({"sub": "1", "role": role, "token_type": "access", "iss": "msoa-auth", "aud": "msoa-api",
                       "iat": now, "exp": now + ttl}, PRIVATE, algorithm="RS256")


def partner_token(scope):
    r = httpx.post(f"{BASE}/oauth/token", data={
        "grant_type": "client_credentials", "scope": scope,
        "client_id": os.getenv("OAUTH_INVENTORY_CLIENT_ID", "inventory-partner"),
        "client_secret": os.environ["OAUTH_INVENTORY_SECRET"]})
    r.raise_for_status()
    return r.json()["access_token"]


def show(label, method, path, token=None, json=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = httpx.request(method, BASE + path, headers=headers, json=json)
    print(f"{label:42} {method:4} {path:30} -> {r.status_code}")


current = httpx.get(f"{BASE}/api/inventory/1").json()["stock"]
same = {"stock": current}  # les tests ne changent pas le stock
url = "/api/inventory/1"
show("7a. sans JWT", "PUT", url, json=same)
show("7b. JWT invalide", "PUT", url, "abc.def.ghi", same)
show("7b. JWT expire", "PUT", url, user_token("ADMIN", -60), same)
show("7c. CUSTOMER", "PUT", url, user_token("CUSTOMER"), same)
show("7d. ADMIN", "PUT", url, user_token("ADMIN"), same)

read = partner_token("inventory:read")
write = partner_token("inventory:read inventory:write")
show("12. sans jeton : lecture", "GET", "/api/inventory")
show("12. scope read : lecture", "GET", "/api/inventory", read)
show("12. scope read : ecriture", "PUT", url, read, same)
show("12. scope write : ecriture", "PUT", url, write, same)
show("12. partenaire : reservation interdite", "POST", "/api/inventory/reserve", write,
     {"items": [{"productId": "1", "quantity": 1}]})
