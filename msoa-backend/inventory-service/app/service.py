import logging
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .events import publisher
from .models import Stock
from .schemas import Item


logger = logging.getLogger("inventory.service")


def merge_items(items: list[Item]) -> dict[str, int]:
    """[{1,2},{1,3}] becomes {"1": 5}"""
    merged: dict[str, int] = defaultdict(int)
    for it in items:
        merged[it.productId] += it.quantity
    return dict(merged)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _detail(db: Session, product_id: str, requested: int) -> dict:
    stock = db.get(Stock, product_id)
    return {
        "productId": product_id,
        "requested": requested,
        "available": stock.quantity if stock else 0,
    }


def _publish(db: Session, product_ids, reason: str) -> None:
    """Q13 : publie la nouvelle quantite, APRES le commit."""
    try:
        for pid in product_ids:
            stock = db.get(Stock, pid)
            if stock:
                publisher.publish_stock(pid, stock.quantity, reason)
    except Exception:
        logger.warning("Publication StockChanged impossible", exc_info=True)


def publish_snapshot(db: Session) -> None:
    """Au demarrage : remplit le read model avec le stock existant (migration, seed)."""
    _publish(db, [s.product_id for s in db.scalars(select(Stock))], "snapshot")


def find_unavailable(db: Session, merged: dict[str, int]) -> list[dict]:
    result = []
    for pid, qty in merged.items():
        stock = db.get(Stock, pid)
        if (stock.quantity if stock else 0) < qty:
            result.append(_detail(db, pid, qty))
    return result


def reserve(db: Session, merged: dict[str, int]) -> list[dict]:
    """All-or-nothing. Returns [] on success, or the list of unavailable items.

    Chaque UPDATE est atomique (WHERE quantity >= qty) et les produits sont traites
    dans un ordre fixe: deux reservations concurrentes ne peuvent pas se bloquer
    mutuellement (deadlock) sur PostgreSQL.
    """
    failed = []
    now = _now()
    for pid, qty in sorted(merged.items()):
        res = db.execute(
            update(Stock)
            .where(Stock.product_id == pid, Stock.quantity >= qty)
            .values(quantity=Stock.quantity - qty, updated_at=now)
        )
        if res.rowcount == 0:
            failed.append(pid)

    if failed:
        db.rollback()  # undo every decrement made in this request
        return [_detail(db, pid, merged[pid]) for pid in failed]

    db.commit()
    _publish(db, sorted(merged), "reserved")
    return []


def release(db: Session, merged: dict[str, int]) -> None:
    now = _now()
    for pid, qty in sorted(merged.items()):
        db.execute(
            update(Stock)
            .where(Stock.product_id == pid)
            .values(quantity=Stock.quantity + qty, updated_at=now)
        )
    db.commit()
    _publish(db, sorted(merged), "released")


def set_stock(db: Session, product_id: str, quantity: int) -> Stock | None:
    stock = db.get(Stock, product_id)
    if not stock:
        return None
    stock.quantity = quantity
    stock.updated_at = _now()
    db.commit()
    _publish(db, [product_id], "updated")
    return stock
