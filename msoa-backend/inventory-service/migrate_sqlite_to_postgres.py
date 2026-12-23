
import argparse
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

from sqlalchemy import create_engine, text

DEFAULT_PG = "postgresql+psycopg2://inventory:inventory@localhost:5432/inventory"
ZIP_MEMBER = "msoa_sqlite_databases/inventory/inventory.db"

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS stocks (
    product_id VARCHAR PRIMARY KEY,
    quantity   INTEGER NOT NULL CHECK (quantity >= 0),
    updated_at VARCHAR
)
"""

UPSERT = """
INSERT INTO stocks (product_id, quantity, updated_at)
VALUES (:product_id, :quantity, :updated_at)
ON CONFLICT (product_id) DO UPDATE
SET quantity = EXCLUDED.quantity, updated_at = EXCLUDED.updated_at
"""


def resolve_source(path: str) -> Path:
    p = Path(path)
    if not p.exists():
        sys.exit(f"Fichier introuvable: {p}")
    if p.suffix.lower() == ".zip":
        tmp = Path(tempfile.mkdtemp())
        with zipfile.ZipFile(p) as z:
            z.extract(ZIP_MEMBER, tmp)
        p = tmp / ZIP_MEMBER
        print(f"Base extraite du zip: {p}")
    return p


def read_source(db_file: Path) -> list[dict]:
    con = sqlite3.connect(db_file)
    try:
        rows = con.execute(
            "SELECT product_id, quantity, updated_at FROM stock ORDER BY product_id"
        ).fetchall()
    finally:
        con.close()
    # product_id (INTEGER dans SQLite) devient une chaine, comme dans le service
    return [
        {"product_id": str(pid), "quantity": qty, "updated_at": upd}
        for pid, qty, upd in rows
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="inventory.db ou le zip fourni")
    ap.add_argument("--pg", default=DEFAULT_PG, help="URL de la base cible")
    args = ap.parse_args()

    source_rows = read_source(resolve_source(args.source))
    print(f"\nSQLite (source): {len(source_rows)} lignes dans la table stock")
    for r in source_rows:
        print("  ", r)

    engine = create_engine(args.pg)
    with engine.begin() as conn:  # une seule transaction: tout ou rien
        conn.execute(text(CREATE_TABLE))
        conn.execute(text(UPSERT), source_rows)

    with engine.connect() as conn:
        target_rows = [
            dict(r._mapping)
            for r in conn.execute(
                text("SELECT product_id, quantity, updated_at FROM stocks ORDER BY product_id")
            )
        ]
    print(f"\nPostgreSQL (cible): {len(target_rows)} lignes dans la table stocks")
    for r in target_rows:
        print("  ", r)

    src = {r["product_id"]: r["quantity"] for r in source_rows}
    dst = {r["product_id"]: r["quantity"] for r in target_rows}
    if src == dst:
        print("\nVERIFICATION OK: memes produits et memes quantites dans les deux bases.")
    else:
        print("\nVERIFICATION ECHOUEE: les deux bases different.")
        print("  source:", src)
        print("  cible :", dst)
        sys.exit(1)


if __name__ == "__main__":
    main()