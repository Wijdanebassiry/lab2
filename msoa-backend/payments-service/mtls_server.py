"""Serveur mTLS de demonstration pour le remboursement Payments (Lab 9, Probleme 3, Q9).

Le serveur exige un certificat client signe par la CA privee (msoa-ca).
Il verifie aussi le CN : seul orders-service peut demander un remboursement.

Usage : python mtls_server.py
Port  : 8443 (variable MTLS_PORT)
"""
import json
import os
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
CERT_DIR = os.getenv("MTLS_CERT_DIR", os.path.join(BASE, "certs"))
PORT = int(os.getenv("MTLS_PORT", "8443"))
ALLOWED_CN = "orders-service"


def make_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(os.path.join(CERT_DIR, "server.crt"),
                        os.path.join(CERT_DIR, "server.key"))
    # Toute connexion sans certificat client valide est refusee pendant le handshake.
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(os.path.join(CERT_DIR, "ca.crt"))
    return ctx


def client_cn(handler: BaseHTTPRequestHandler) -> str | None:
    cert = handler.connection.getpeercert()
    if not cert:
        return None
    for rdn in cert.get("subject", ()):
        for key, value in rdn:
            if key == "commonName":
                return value
    return None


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
            cn = client_cn(self)
            if cn != ALLOWED_CN:
                self._json(403, {"message": "Client certificate not allowed."})
                return
            self._json(200, {"message": "Refund processed.", "orderId": order_id,
                             "client": cn})
            return

        self._json(404, {"message": "Not found."})

    def log_message(self, fmt, *args):
        print("mTLS %s - %s" % (self.client_address[0], fmt % args), flush=True)


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.socket = make_context().wrap_socket(server.socket, server_side=True)
    print(f"mTLS server on https://localhost:{PORT} (CN autorise: {ALLOWED_CN})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
