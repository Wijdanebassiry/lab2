"""Saga en choregraphie et evenements StockChanged (sans broker)."""
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import service
from app.database import Base
from app.events import publisher, stock_envelope
from app.models import Stock
from app.saga import handle


@pytest.fixture
def Session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'saga.db'}")
    Session = sessionmaker(bind=engine, autoflush=False)
    Base.metadata.create_all(engine)
    with Session() as db:
        db.add(Stock(product_id="1", quantity=8))  # 10 - 2 deja reserves
        db.commit()
    return Session


@pytest.fixture
def published(monkeypatch):
    calls = []
    monkeypatch.setattr(publisher, "publish_stock", lambda *a: calls.append(a))
    return calls


def event(event_type, order_id="o1"):
    data = {"orderId": order_id, "userId": "u1"}
    if event_type == "OrderCreated":
        data["items"] = [{"productId": 1, "quantity": 2, "price": 10}]
    return json.dumps({"eventType": event_type, "data": data})


def stock(Session):
    with Session() as db:
        return db.get(Stock, "1").quantity


def test_cancel_releases_stock_once(Session, published):
    assert handle(event("OrderCreated"), Session) == "recorded"
    assert stock(Session) == 8
    assert handle(event("OrderCancelled"), Session) == "released"
    assert handle(event("OrderCancelled"), Session) == "ignored"
    assert handle(event("OrderCreated"), Session) == "ignored"
    assert stock(Session) == 10
    assert published == [("1", 10, "released")]


def test_unknown_and_invalid_messages(Session):
    assert handle(event("OrderCancelled", "inconnu"), Session) == "ignored"
    assert handle("pas du json", Session) == "rejected"
    assert stock(Session) == 8


def test_reserve_publishes_new_stock_only_on_success(Session, published):
    with Session() as db:
        assert service.reserve(db, {"1": 3}) == []
        assert service.reserve(db, {"1": 99})
    assert published == [("1", 5, "reserved")]


def test_event_matches_contract():
    path = Path(__file__).resolve().parents[2] / "contracts" / "event.envelope.v1.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    errors = Draft202012Validator(schema).iter_errors(stock_envelope("1", 5, "reserved"))
    assert list(errors) == []
