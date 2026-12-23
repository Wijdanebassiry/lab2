"""Lab 8 - Q7 : migration des donnees Payments de SQLite vers PostgreSQL.

Usage (Windows cmd, venv active) :
    python migrate_sqlite_to_postgres.py
    python migrate_sqlite_to_postgres.py --sqlite data/payments.db ^
        --pg postgresql+psycopg2://payments:payments@localhost:5432/payments
"""
import argparse
import os
import sqlite3
import sys
from collections import Counter

from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

# Les modeles et la configuration viennent du service lui-meme : un seul schema.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app.database import Base  # noqa: E402
from app.models import Payment  # noqa: E402

BATCH = 500
DEFAULT_PG = "postgresql+psycopg2://payments:payments@localhost:5432/payments"
DEFAULT_SQLITE = os.path.join("data", "payments.db")


def normalize_pg_url(url: str) -> str:
    """Accepte postgres:// ou postgresql:// et force le pilote psycopg2."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def ensure_sqlite_columns(path: str) -> None:
    """Ajoute les colonnes du modele SQLAlchemy si la base SQLite vient d'un
    ancien schema (par exemple payments.db du zip MSOA_TP_SQLite_6_Services)."""
    con = sqlite3.connect(path)
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(payments)")}
        if not cols:
            return
        additions = {
            "currency": "TEXT DEFAULT 'MAD'",
            "gateway_ref": "TEXT",
            "failure_reason": "TEXT",
        }
        added = []
        for name, ddl in additions.items():
            if name not in cols:
                con.execute(f"ALTER TABLE payments ADD COLUMN {name} {ddl}")
                added.append(name)
        if added:
            con.commit()
            print(f"Colonnes ajoutees dans SQLite : {', '.join(added)}")
    finally:
        con.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Migration SQLite -> PostgreSQL (table payments)")
    parser.add_argument("--sqlite", default=DEFAULT_SQLITE, help="chemin du fichier SQLite source")
    parser.add_argument("--pg", default=os.getenv("PG_URL", DEFAULT_PG),
                        help="URL PostgreSQL cible")
    args = parser.parse_args()

    if not os.path.exists(args.sqlite):
        print(f"[ERREUR] Fichier SQLite introuvable : {args.sqlite}")
        return 1

    ensure_sqlite_columns(args.sqlite)

    sqlite_url = "sqlite:///" + os.path.abspath(args.sqlite).replace("\\", "/")
    pg_url = normalize_pg_url(args.pg)
    print(f"Source      : {sqlite_url}")
    print(f"Destination : {pg_url}")

    src_engine = create_engine(sqlite_url)
    dst_engine = create_engine(pg_url, pool_pre_ping=True)

    table = Payment.__table__
    Base.metadata.create_all(bind=dst_engine)

    with src_engine.connect() as src:
        rows = src.execute(select(table)).mappings().all()
        src_count = src.execute(select(func.count()).select_from(table)).scalar_one()

    print(f"Lignes lues dans SQLite : {src_count}")
    if not rows:
        print("Rien a copier.")
        return 0

    inserted = 0
    with dst_engine.begin() as dst:
        for start in range(0, len(rows), BATCH):
            chunk = [dict(r) for r in rows[start:start + BATCH]]
            stmt = pg_insert(table).values(chunk).on_conflict_do_nothing(index_elements=["id"])
            result = dst.execute(stmt)
            inserted += result.rowcount if result.rowcount and result.rowcount > 0 else 0
            print(f"  paquet {start + 1}-{start + len(chunk)} envoye")

    # Verification
    with dst_engine.connect() as dst:
        dst_count = dst.execute(select(func.count()).select_from(table)).scalar_one()
        dst_ids = {r[0] for r in dst.execute(select(table.c.id))}
        status_rows = dst.execute(
            select(table.c.status, func.count()).group_by(table.c.status)
        ).all()

    src_ids = {r["id"] for r in rows}
    missing = src_ids - dst_ids
    src_status = Counter(r["status"] for r in rows)

    print("\n--- Verification ---")
    print(f"SQLite      : {src_count} lignes")
    print(f"PostgreSQL  : {dst_count} lignes ({inserted} nouvelles lors de cet essai)")
    print(f"Manquantes  : {len(missing)}")
    print("Statuts SQLite    :", dict(src_status))
    print("Statuts PostgreSQL:", dict(status_rows))

    if missing:
        print("[ECHEC] Des identifiants SQLite manquent dans PostgreSQL.")
        return 2
    if dst_count < src_count:
        print("[ECHEC] PostgreSQL contient moins de lignes que SQLite.")
        return 2
    print("[OK] Migration verifiee : toutes les lignes SQLite sont dans PostgreSQL.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())