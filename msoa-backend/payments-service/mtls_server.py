"""Passerelle mTLS du remboursement Payments (Lab 9, Probleme 3, Q9).

Le remboursement n'est accessible qu'en mTLS :
  1. le client presente un certificat signe par la CA privee msoa-ca ;
  2. le CN du certificat doit etre "orders-service" ;
  3. la passerelle transmet la demande au vrai endpoint interne de Payments
     (POST /api/payments/order/{order_id}/refund, protege par X-Internal-Token),
     qui execute le remboursement reel et publie PaymentRefunded.

Sans certificat client, ou avec un certificat d'une autre CA : echec du
handshake TLS. Avec un certificat valide mais un autre CN : 403.
Si le service Payments est indisponible : 503.

Usage : python mtls_server.py
Port  : 8443 (variable MTLS_PORT)
"""
import json
import os
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

BASE = os.path.dirname(os.path.abspath(__file__))
CERT_DIR = os.getenv("MTLS_CERT_DIR", os.path.join(BASE, "certs"))
PORT = int(os.getenv("MTLS_PORT", "8443"))
ALLOWED_CN = os.getenv("MTLS_ALLOWED_CN", "orders-service")
PAYMENTS_URL = os.getenv("PAYMENTS_URL", "http://127.0.0.1:8085").rstrip("/")
INTERNAL_TOKEN = os.getenv("INTERNAL_TOKEN", "")
TIMEOUT = float(os.getenv("MTLS_UPSTREAM_TIMEOUT", "10"))


def make_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(os.path.join(CERT_DIR, "server.crt"),
                        os.path.join(CERT_DIR, "server.key"))
    # Toute connexion sans certificat client signe par msoa-ca est refusee
    # pendant le handshake TLS.
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(os.path.join(CERT_DIR, "ca.crt"))
    return ctx


def common_name(cert: dict | None) -> str | None:
    """Extrait le CN d'un certificat client (dict getpeercert de ssl)."""
    if not cert:
        return None
    for rdn in cert.get("subject", ()):
        for key, value in rdn:
            if key == "commonName":
                return value
    return None


def is_allowed(cert: dict | None) -> bool:
    """Seul un certificat client valide avec CN=orders-service est accepte."""
    return common_name(cert) == ALLOWED_CN


def forward_refund(order_id: str) -> tuple[int, dict]:
    """Appelle le vrai endpoint interne de remboursement de Payments."""
    if not INTERNAL_TOKEN:
        return 503, {"message": "Internal token not configured."}
    try:
        r = httpx.post(
            f"{PAYMENTS_URL}/api/payments/order/{order_id}/refund",
            headers={"X-Internal-Token": INTERNAL_TOKEN},
            timeout=TIMEOUT,
        )
    except httpx.RequestError:
        return 503, {"message": "Payments service unavailable."}
    try:
        body = r.json()
    except ValueError:
        body = {"message": "Unexpected payments response."}
    return r.status_code, body


class Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)

        parts = self.path.strip("/").split("/")
        # POST /api/payments/order/{order_id}/refund
        if len(parts) == 5 and parts[:3] == ["api", "payments", "order"] and parts[4] == "refund":
            order_id = parts[3]
            cert = self.connection.getpeercert()
            if not is_allowed(cert):
                self._json(403, {"message": "Client certificate not allowed."})
                return
            status, body = forward_refund(order_id)
            self._json(status, body)
            return

        self._json(404, {"message": "Not found."})

    def log_message(self, fmt, *args):
        print("mTLS %s - %s" % (self.client_address[0], fmt % args), flush=True)


def main() -> None:
    if not INTERNAL_TOKEN:
        print("ATTENTION : INTERNAL_TOKEN absent, les remboursements repondront 503",
              flush=True)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.socket = make_context().wrap_socket(server.socket, server_side=True)
    print(f"mTLS gateway on https://localhost:{PORT} -> {PAYMENTS_URL} "
          f"(CN autorise: {ALLOWED_CN})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
