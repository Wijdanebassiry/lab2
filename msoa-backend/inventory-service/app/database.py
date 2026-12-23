import logging
import os
import time

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

logger = logging.getLogger("inventory.db")

# SQLite en local (par defaut), PostgreSQL en conteneur / Kubernetes:
#   DATABASE_URL=postgresql+psycopg2://inventory:inventory@inventory-db:5432/inventory
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/inventory.db")
if DATABASE_URL.startswith("postgres://"):  # ancien schema, refuse par SQLAlchemy
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

IS_SQLITE = DATABASE_URL.startswith("sqlite")

if IS_SQLITE and ":memory:" not in DATABASE_URL:
    path = DATABASE_URL.replace("sqlite:///", "", 1)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
    pool_pre_ping=not IS_SQLITE,  # recree les connexions coupees (redemarrage de la base)
)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def wait_for_db(retries: int = 30, delay: float = 2.0) -> None:
    """Attend que la base accepte les connexions (PostgreSQL peut demarrer apres le service)."""
    for attempt in range(1, retries + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("Database is ready")
            return
        except OperationalError as exc:
            logger.warning("Database not ready (%s/%s): %s", attempt, retries, exc.__class__.__name__)
            time.sleep(delay)
    raise RuntimeError(f"Database unreachable after {retries} attempts")