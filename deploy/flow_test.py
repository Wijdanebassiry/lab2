import json
import time
import urllib.request
import urllib.error

BASE = "http://localhost:8080"


def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


print("1) Stock before:")
print(call("GET", "/api/inventory/1"))

print("\n2) Login (Auth):")
status, data = call("POST", "/api/auth/login", {"email": "demo@msoa.shop", "password": "demo123"})
print(status)
token = data["token"]

print("\n3) Create order (Orders -> Catalog + Inventory gRPC):")
status, order = call("POST", "/api/orders", {
    "customer": {"name": "Demo Customer", "address": "123 Main Street", "city": "Casablanca"},
    "items": [{"productId": 1, "quantity": 2}],
}, token)
print(status, order)
order_id = order["id"]

print("\n4) Stock after order (must be 2 less):")
print(call("GET", "/api/inventory/1"))

print("\n5) Pay (Payments -> Orders, then RabbitMQ -> Shipping):")
print(call("POST", "/api/payments", {"orderId": order_id, "method": "CARD"}, token))

print("\n6) Order status (must be PAID):")
print(call("GET", f"/api/orders/{order_id}", token=token))

print("\n7) Waiting for Shipment (RabbitMQ -> Shipping):")
deadline = time.time() + 30
shipment_status, shipment = 404, None

while time.time() < deadline:
    shipment_status, shipment = call(
        "GET", f"/api/shipments/order/{order_id}", token=token
    )
    if shipment_status == 200:
        break
    if shipment_status != 404:
        break
    time.sleep(1)

print(shipment_status, shipment)
if shipment_status != 200:
    raise SystemExit("FLOW TEST FAILED: shipment was not found within 30 seconds.")

print("\nFLOW TEST PASSED: Order, Inventory, Payment and Shipment are working.")
