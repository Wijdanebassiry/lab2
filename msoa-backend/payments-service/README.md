# Payment Service (port 8085)

Microservice that processes payments for orders. Built with FastAPI and SQLite.
It owns the payment data only; order totals and statuses are read from the Orders service.

## Run locally

```bash
python -m venv venv
venv\Scripts\activate            # Windows (cmd)
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --port 8085 --reload
```

Swagger docs: http://localhost:8085/docs | OpenAPI file: `payment-openapi.json`

## Endpoints

| Method | URL | Description |
|---|---|---|
| POST | /api/payments | pay an order, body `{ "orderId": "...", "method": "CARD" }` |
| GET | /api/payments/order/{orderId} | payment of an order (404 if none) |
| GET | /api/payments | list all payments |
| GET | /health | health check |

`method` is `CARD` (default), `CASH`, or `TEST_DECLINE` / `TEST_TIMEOUT` for the simulated failure scenarios. Any other value is rejected with 422. The amount is never sent by the client: it is read from Orders.


Response 201:

```json
{
  "id": "uuid",
  "orderId": "order-demo-001",
  "amount": 250.0,
  "method": "CARD",
  "status": "SUCCESS",
  "createdAt": "2026-11-07T14:00:00Z"
}
```

Errors are returned as `{ "message": "...", "detail": "..." }`:

| Code | Meaning |
|---|---|
| 404 | Order not found |
| 409 | Order is not awaiting payment / payment already done |
| 402 | Payment declined |
| 503 | Orders service or payment provider unavailable |
| 422 | Invalid request body |

Payment statuses: `SUCCESS`, `FAILED`, `REFUNDED`, `PENDING`.

## Dependency on Orders

Payments calls the Orders service (`ORDERS_URL`, default `http://localhost:8084`):

- `GET /api/orders/{id}`: reads `total` and `status` (must be `PENDING_PAYMENT`).
- `PATCH /api/orders/{id}/status` with `{ "status": "PAID" }` after a successful charge.

If the `PATCH` fails after a charge, the payment is refunded automatically (status `REFUNDED`) and the service answers 503.


## Test scenarios (simulated payment provider)

| `method` | Result |
|---|---|
| `CARD`, `CASH` | 201, `SUCCESS` |
| `TEST_DECLINE` | 402, order stays `PENDING_PAYMENT` |
| `TEST_TIMEOUT` | 503, provider unavailable |
| order total > 50000 | 402, limit exceeded |

After a failure, the same order can be paid again. After a `SUCCESS`, it cannot (409).

## Tests

```bash
python -m pytest -q
```

12 automated tests use a fake Orders client. `fake_orders.py` is a small stand-in for Orders (port 8084) for manual tests:

```bash
python -m uvicorn fake_orders:app --port 8084
```


## Configuration

| Variable | Default |
|---|---|
| `ORDERS_URL` | `http://localhost:8084` |
| `DATABASE_URL` | `sqlite:///./data/payments.db` |

## Kafka (Lab 4, cas 3)

Payments publishes events to the topic `payments.events` (key = `orderId`), using the
common envelope defined in `contracts/event.envelope.v1.schema.json`.

| Event | When |
|---|---|
| `PaymentCompleted` (orderId, paymentId, amount, method) | payment succeeded and the order is `PAID` |
| `PaymentFailed` (orderId, method, reason) | payment declined or provider timeout |

Events are published after the database commit, from a background thread. A Kafka outage
never makes a payment fail (3 retries, then the event is dropped and logged).
Limit: an event emitted during a long outage is lost (an outbox table would fix it).

| Variable | Default |
|---|---|
| `KAFKA_BOOTSTRAP` | `localhost:9092` |
| `KAFKA_ENABLED` | `true` (set to `false` to disable) |

Tests: `python -m pytest -q` (Kafka is disabled in tests; the broker is not required).

## Lab 9 security

- **JWT (Probleme 2)**: every `/api/payments` route verifies the RS256 token
  locally with Auth's public key (`AUTH_PUBLIC_KEY_PATH` or `AUTH_PUBLIC_KEY`,
  `AUTH_ISSUER=msoa-auth`, `AUTH_AUDIENCE=msoa-api`). On Kubernetes the
  ConfigMap key `jwt-public.pem` is mounted as `/etc/auth/jwt-public.pem`.
  The mounted file name and `AUTH_PUBLIC_KEY_PATH` must match, else the
  service answers 503 `Authentication key not available.`
- **OAuth (Probleme 4)**: Auth is the only authorization server. The external
  accounting client gets its `payments:read` token from Auth
  (`POST /api/auth/oauth/token`, client `accounting-client`). Payments has no
  `/oauth/token` endpoint and accepts only RS256 tokens signed by Auth. That
  token can read payments only. Payments itself uses Auth OAuth (`orders:pay`)
  for Orders.
- **mTLS refund (Probleme 3, Q9)**: refund is exposed in mTLS only.
  `mtls_server.py` is the TLS gateway: it requires a client certificate signed
  by the private CA `msoa-ca`, with CN `orders-service`, then forwards the call
  to the real internal refund endpoint (`X-Internal-Token`).

```bash
bash gen-certs.sh      # CA privee + certificats de test (non versionnes)
python mtls_server.py  # port 8443 -> PAYMENTS_URL (defaut http://127.0.0.1:8085)
bash test-mtls.sh      # 4 tests: Orders 200, sans cert echec TLS, autre CA echec TLS, Shipping 403
```

Kubernetes (a faire une seule fois dans le cluster, aucun secret dans Git):

```bash
kubectl create secret generic payments-internal --from-literal=token='<jeton-interne>'
kubectl create secret generic payments-mtls-certs \
  --from-file=server.crt=certs/server.crt --from-file=server.key=certs/server.key \
  --from-file=ca.crt=certs/ca.crt
kubectl apply -f k8s/payments-service/deployment.yaml \
  -f k8s/payments-service/mtls-deployment.yaml -f k8s/payments-service/mtls-service.yaml
```

Orders appelle alors `POST https://payments-mtls:8443/api/payments/order/{id}/refund`
avec son certificat client (CN `orders-service`).

Le generateur de charge (`k8s/payments-service/load-generator.yaml`) demande
aussi un jeton OAuth a Auth (client `accounting-client`, scope `payments:read`)
puis appelle `GET /api/payments` avec ce jeton.