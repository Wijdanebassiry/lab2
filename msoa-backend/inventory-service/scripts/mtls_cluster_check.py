"""Lab 9, Question 10 contre un Inventory DEJA DEPLOYE (Kubernetes, Docker...).

1) Generer les certificats une fois :   python scripts/gen_certs.py      (dossier certs/)
2) Ouvrir le port gRPC du cluster :     kubectl port-forward svc/inventory-service 50051:50051
3) Lancer (depuis inventory-service) :  python scripts/mtls_cluster_check.py [cible] [dossier_certs]
   Valeurs par defaut : localhost:50051  et  certs/
Le certificat serveur contient localhost dans ses SAN : le nom verifie est donc localhost.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import grpc  # noqa: E402

from app.grpc_gen import inventory_pb2, inventory_pb2_grpc  # noqa: E402

CASES = [
    ("Certificat Orders valide", "orders"),
    ("Aucun certificat client", None),
    ("Certificat d'une CA non fiable", "rogue"),
    ("Certificat Shipping (CA fiable)", "shipping"),
]


def call(certs: Path, target: str, client: str | None) -> str:
    credentials = grpc.ssl_channel_credentials(
        (certs / "ca.crt").read_bytes(),
        (certs / f"{client}.key").read_bytes() if client else None,
        (certs / f"{client}.crt").read_bytes() if client else None,
    )
    request = inventory_pb2.StockRequest(items=[inventory_pb2.StockItem(product_id="1", quantity=1)])
    with grpc.secure_channel(target, credentials) as channel:
        try:
            inventory_pb2_grpc.InventoryStub(channel).CheckAvailability(request, timeout=5)
            return "OK"
        except grpc.RpcError as exc:
            return exc.code().name


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "localhost:50051"
    certs = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "certs"
    print(f"Cible : {target}   Certificats : {certs}")
    for label, client in CASES:
        print(f"{label:35} -> {call(certs, target, client)}")
