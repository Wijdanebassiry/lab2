#!/usr/bin/env bash
# Lab 9 - Probleme 3 (Q10) : 4 tests de la passerelle mTLS (mtls_server.py).
# La passerelle appelle le VRAI endpoint de remboursement de Payments.
# Prerequis : bash gen-certs.sh deja lance.
# Usage (Git Bash) : bash test-mtls.sh
set -uo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
C="$DIR/certs"
URL="https://localhost:8443/api/payments/order/ORD-1/refund"
if [ -n "${PYTHON:-}" ]; then
  PY="$PYTHON"
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  PY=python3
fi

if [ ! -f "$C/server.crt" ]; then
  echo "Certificats absents : lancez d'abord bash gen-certs.sh"
  exit 1
fi

cd "$DIR" || exit 1

# Base SQLite de test + paiement SUCCESS deja existant pour ORD-1.
export DATABASE_URL="sqlite:///./certs/mtls_test.db"
export KAFKA_ENABLED="false"
export INTERNAL_TOKEN="mtls-test-internal-token"

"$PY" - <<'EOF'
from app.database import Base, SessionLocal, engine
from app.models import Payment

Base.metadata.create_all(bind=engine)
db = SessionLocal()
db.query(Payment).filter_by(order_id="ORD-1").delete(synchronize_session=False)
db.add(Payment(id="mtls-p1", order_id="ORD-1", amount=10.0,
               method="CARD", status="SUCCESS", gateway_ref="gw-mtls"))
db.commit()
db.close()
EOF

# 1. Le vrai service Payments (endpoint interne de remboursement).
"$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8085 > "$C/payments.log" 2>&1 &
PAY_PID=$!

# 2. La passerelle mTLS devant Payments.
MTLS_PORT=8443 MTLS_CERT_DIR="$C" PAYMENTS_URL="http://127.0.0.1:8085" \
  INTERNAL_TOKEN="$INTERNAL_TOKEN" \
  "$PY" "$DIR/mtls_server.py" > "$C/server.log" 2>&1 &
GW_PID=$!

trap 'kill $GW_PID $PAY_PID 2>/dev/null || true' EXIT
sleep 4

run() {
  local title="$1"; shift
  echo "== $title =="
  curl -sS -i "$@" -X POST "$URL"
  rc=$?
  echo
  echo "curl exit code: $rc"
  echo
}

run "1. Certificat Orders valide (attendu 200 + status REFUNDED)" \
  --cacert "$C/ca.crt" --cert "$C/orders.crt" --key "$C/orders.key"

run "2. Sans certificat client (attendu echec TLS)" \
  --cacert "$C/ca.crt"

run "3. Certificat d'une autre CA (attendu echec TLS)" \
  --cacert "$C/ca.crt" --cert "$C/rogue.crt" --key "$C/rogue.key"

run "4. Certificat Shipping CN=shipping-service (attendu 403)" \
  --cacert "$C/ca.crt" --cert "$C/shipping.crt" --key "$C/shipping.key"
