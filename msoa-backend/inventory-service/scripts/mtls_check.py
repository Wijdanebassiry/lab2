"""Lab 9, Question 10 : quatre connexions gRPC vers un serveur Inventory mTLS.

Usage (depuis inventory-service) : python scripts/mtls_check.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import grpc  # noqa: E402

from gen_certs import generate  # noqa: E402


def call(certs: Path, port: int, client: str | None) -> str:
    def read(name):
        return (certs / name).read_bytes()

    credentials = grpc.ssl_channel_credentials(
        read("ca.crt"),
        read(f"{client}.key") if client else None,
        read(f"{client}.crt") if client else None,
    )
    from app.grpc_gen import inventory_pb2, inventory_pb2_grpc

    with grpc.secure_channel(f"localhost:{port}", credentials) as channel:
        request = inventory_pb2.StockRequest(
            items=[inventory_pb2.StockItem(product_id="1", quantity=1)])
        try:
            inventory_pb2_grpc.InventoryStub(channel).CheckAvailability(request, timeout=3)
            return "OK"
        except grpc.RpcError as exc:
            return exc.code().name


def run(certs: Path) -> list[str]:
    os.environ.update(GRPC_TLS_CERT=str(certs / "server.crt"),
                      GRPC_TLS_KEY=str(certs / "server.key"),
                      GRPC_TLS_CA=str(certs / "ca.crt"))
    from app import grpc_server
    from app.database import Base, engine

    Base.metadata.create_all(engine)
    server, port = grpc_server.build_server(0)
    server.start()
    try:
        return [call(certs, port, c) for c in ("orders", None, "rogue", "shipping")]
    finally:
        server.stop(None)
        for name in ("GRPC_TLS_CERT", "GRPC_TLS_KEY", "GRPC_TLS_CA"):
            os.environ.pop(name)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DATABASE_URL"] = f"sqlite:///{Path(tmp).as_posix()}/mtls.db"
        results = run(generate(Path(tmp)))
        from app.database import engine

        engine.dispose()  # libere le fichier avant sa suppression (Windows)
    labels = ["Certificat Orders valide", "Aucun certificat client",
              "Certificat d'une CA non fiable", "Certificat Shipping (CA fiable)"]
    for label, result in zip(labels, results):
        print(f"{label:35} -> {result}")
