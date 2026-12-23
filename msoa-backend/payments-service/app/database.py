import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker


def _database_url() -> str:
    """URL de la base. Lab 8 : PostgreSQL via DATABASE_URL.
    Par defaut SQLite, pour garder les tests locaux sans serveur."""
    url = os.getenv("DATABASE_URL", "sqlite:///./data/payments.db")
    # Accepte postgres:// et postgresql://, et force le pilote psycopg2.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


DATABASE_URL = _database_url()

if DATABASE_URL.startswith("sqlite"):
    os.makedirs("data", exist_ok=True)
    # SQLite seulement : check_same_thread pour FastAPI (threads).
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    # PostgreSQL (Lab 8) : pool de connexions + verification avant chaque usage.
    engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=5, max_overflow=10)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()