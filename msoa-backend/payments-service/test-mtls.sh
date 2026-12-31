#!/usr/bin/env bash
# Lab 9 - Probleme 3 (Q10) : 4 tests de la passerelle mTLS (mtls_server.py).
# La passerelle appelle le VRAI endpoint de remboursement de Payments.
# Prerequis : bash gen-certs.sh deja lance.
# Usage (Git Bash) : bash test-mtls.sh
# Les requetes HTTPS sont faites par Python (ssl + urllib) : le curl de
# Windows (schannel) ne lit pas les certificats PEM.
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

# Chemin utilisable par Python Windows (C:/...) sous Git Bash.
winpath() {
  if [ -z "$1" ]; then
    echo ""
  elif command -v cygpath >/dev/null 2>&1; then
    cygpath -m "$1"
  else
    echo "$1"
  fi
}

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
MTLS_PORT=8443 MTLS_CERT_DIR="$(winpath "$C")" PAYMENTS_URL="http://127.0.0.1:8085" \
  INTERNAL_TOKEN="$INTERNAL_TOKEN" \
  "$PY" "$DIR/mtls_server.py" > "$C/server.log" 2>&1 &
GW_PID=$!

trap 'kill $GW_PID $PAY_PID 2>/dev/null || true' EXIT
sleep 4

run() {
  local title="$1" cert="$2" key="$3"
  echo "== $title =="
  "$PY" - "$URL" "$(winpath "$C/ca.crt")" "$(winpath "$cert")" "$(winpath "$key")" <<'EOF'
import ssl
import sys
import urllib.error
import urllib.request

url, ca, cert, key = sys.argv[1:5]
ctx = ssl.create_default_context(cafile=ca)
if cert:
    ctx.load_cert_chain(certfile=cert, keyfile=key)
req = urllib.request.Request(url, data=b"", method="POST")
try:
    with urllib.request.urlopen(req, context=ctx, timeout=10) as r:
        print("HTTP", r.status)
        print(r.read().decode())
        print("attendu: 200 + REFUNDED")
except urllib.error.HTTPError as e:
    print("HTTP", e.code)
    print(e.read().decode())
    print("attendu: 403")
except Exception as e:
    print("echec TLS:", type(e).__name__, e)
    print("attendu: echec TLS")
EOF
  echo
}

run "1. Certificat Orders valide (attendu 200 + status REFUNDED)" \
  "$C/orders.crt" "$C/orders.key"

run "2. Sans certificat client (attendu echec TLS)" "" ""

run "3. Certificat d'une autre CA (attendu echec TLS)" \
  "$C/rogue.crt" "$C/rogue.key"

run "4. Certificat Shipping CN=shipping-service (attendu 403)" \
  "$C/shipping.crt" "$C/shipping.key"
