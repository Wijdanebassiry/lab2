import json
import urllib.request

services = {
    "auth-service": "http://auth-service:8081",
    "catalog-service": "http://catalog-service:8082",
    "inventory-service": "http://inventory-service:8083",
    "orders-service": "http://orders-service:8084",
    "payments-service": "http://payments-service:8085",
    "shipping-service": "http://shipping-service:8086",
}

for name, address in services.items():
    req = urllib.request.Request(
        "http://localhost:8080/registry/register",
        data=json.dumps({"name": name, "address": address}).encode(),
        headers={"Content-Type": "application/json"},
    )
    print(name, urllib.request.urlopen(req).read().decode())