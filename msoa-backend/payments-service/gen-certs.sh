#!/usr/bin/env bash
# Lab 9 - Probleme 3 (Q9) : genere la CA privee et les certificats de test mTLS.
# Usage (Git Bash) : bash gen-certs.sh
set -euo pipefail

# Git Bash (Windows) convertit "/CN=..." en chemin Windows et casse openssl.
# Ces deux variables desactivent cette conversion.
export MSYS_NO_PATHCONV=1
export MSYS2_ARG_CONV_EXCL='*'

DIR="$(cd "$(dirname "$0")" && pwd)"
CERTS="$DIR/certs"
rm -rf "$CERTS"
mkdir -p "$CERTS"
cd "$CERTS"

cat > server.ext <<EOF
subjectAltName=DNS:localhost,DNS:payments-service,IP:127.0.0.1
extendedKeyUsage=serverAuth
EOF

cat > client.ext <<EOF
extendedKeyUsage=clientAuth
EOF

# 1. CA privee "msoa-ca" (autorite de certification interne)
# keyUsage=keyCertSign est exige par Python/OpenSSL sous Windows.
openssl genrsa -out ca.key 2048 2>/dev/null
openssl req -x509 -new -nodes -key ca.key -sha256 -days 365 \
  -subj "/CN=msoa-ca" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -out ca.crt

# 2. Certificat serveur de Payments (CN=payments-service)
openssl genrsa -out server.key 2048 2>/dev/null
openssl req -new -key server.key -subj "/CN=payments-service" -out server.csr
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -days 365 -sha256 -extfile server.ext -out server.crt

# 3. Certificat client Orders (CN=orders-service) : autorise a demander un refund
openssl genrsa -out orders.key 2048 2>/dev/null
openssl req -new -key orders.key -subj "/CN=orders-service" -out orders.csr
openssl x509 -req -in orders.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -days 365 -sha256 -extfile client.ext -out orders.crt

# 4. Certificat client Shipping (CN=shipping-service) : signe par la CA, mais mauvais CN
openssl genrsa -out shipping.key 2048 2>/dev/null
openssl req -new -key shipping.key -subj "/CN=shipping-service" -out shipping.csr
openssl x509 -req -in shipping.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -days 365 -sha256 -extfile client.ext -out shipping.crt

# 5. Seconde CA "rogue-ca" non fiable et son certificat client (meme CN Orders)
openssl genrsa -out rogue-ca.key 2048 2>/dev/null
openssl req -x509 -new -nodes -key rogue-ca.key -sha256 -days 365 \
  -subj "/CN=rogue-ca" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -out rogue-ca.crt
openssl genrsa -out rogue.key 2048 2>/dev/null
openssl req -new -key rogue.key -subj "/CN=orders-service" -out rogue.csr
openssl x509 -req -in rogue.csr -CA rogue-ca.crt -CAkey rogue-ca.key -CAcreateserial \
  -days 365 -sha256 -extfile client.ext -out rogue.crt

rm -f ./*.csr ./*.ext ./*.srl

echo "Certificats crees dans $CERTS :"
ls "$CERTS"
