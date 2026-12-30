from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class Stock(Base):
    __tablename__ = "stocks"

    product_id: Mapped[str] = mapped_column(String, primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    # date de derniere modification (colonne de la base fournie, conservee a la migration)
    updated_at: Mapped[str | None] = mapped_column(String, nullable=True)


class Reservation(Base):
    """Articles reserves par commande, pour la compensation de la saga."""
    __tablename__ = "reservations"

    order_id: Mapped[str] = mapped_column(String, primary_key=True)
    items: Mapped[str] = mapped_column(String, nullable=False)   # JSON {productId: quantity}
    status: Mapped[str] = mapped_column(String, nullable=False)  # RESERVED | RELEASED
