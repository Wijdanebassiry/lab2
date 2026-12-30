#!/usr/bin/env bash
# Lab 9 - Probleme 3 (Q10) : 4 tests du serveur mTLS (mtls_server.py).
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

"$PY" "$DIR/mtls_server.py" > "$C/server.log" 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null || true' EXIT
sleep 2

run() {
  local title="$1"; shift
  echo "== $title =="
  curl -sS -i "$@" -X POST "$URL"
  rc=$?
  echo
  echo "curl exit code: $rc"
  echo
}

run "1. Certificat Orders valide (attendu 200)" \
  --cacert "$C/ca.crt" --cert "$C/orders.crt" --key "$C/orders.key"

run "2. Sans certificat client (attendu echec TLS)" \
  --cacert "$C/ca.crt"

run "3. Certificat d'une autre CA (attendu echec TLS)" \
  --cacert "$C/ca.crt" --cert "$C/rogue.crt" --key "$C/rogue.key"

run "4. Certificat Shipping CN=shipping-service (attendu 403)" \
  --cacert "$C/ca.crt" --cert "$C/shipping.crt" --key "$C/shipping.key"
