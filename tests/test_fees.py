from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import bnpl.db as db
from bnpl.api import create_app
from bnpl.fees.service import charge_late_fee

# Zara, 120 in 3 instalments: due 1 Dec, 31 Dec and 30 Jan
ZARA = {
    "merchant": "Zara",
    "provider": "Klarna",
    "total": "120.00",
    "purchase_date": "2026-12-01",
    "count": 3,
    "interval_days": 30,
    "first_due": "2026-12-01",
}

# Klarna charges 7.50 for each late instalment
KLARNA = {
    "name": "Klarna",
    "instalments": 3,
    "interval_days": 30,
    "late_fee_rule": "7.50 for each late instalment",
    "fixed_fee": "7.50",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    # a fresh database for each test, with the Zara purchase in it
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(db, "engine", engine)
    with TestClient(create_app()) as client:
        client.post("/api/providers/", json=KLARNA)
        client.post("/api/purchases/", json=ZARA)
        yield client
    engine.dispose()


def add_fee(client, instalment=1, day="2026-12-08"):
    fee = {"purchase_id": 1, "instalment_number": instalment, "checked_on": day}
    return client.post("/api/fees/", json=fee)


# logic


def charge(purchase, instalment, day):
    with Session(db.engine, expire_on_commit=False) as session:
        return charge_late_fee(session, purchase, instalment, day)


def test_late_fee(client):
    fee = charge(1, 1, date(2026, 12, 8))
    assert fee.days_late == 7
    assert fee.amount == Decimal("7.50")  # what Klarna charges


def test_provider_not_added(client):
    # bought with Scalapay, but Scalapay isn't in the providers list
    client.post("/api/purchases/", json={**ZARA, "provider": "Scalapay"})
    with pytest.raises(ValueError, match="Scalapay"):
        charge(2, 1, date(2026, 12, 8))


def test_not_late_yet(client):
    with pytest.raises(ValueError):
        charge(1, 2, date(2026, 12, 8))


def test_due_day_is_not_late(client):
    with pytest.raises(ValueError):
        charge(1, 1, date(2026, 12, 1))


def test_no_double_fee(client):
    charge(1, 1, date(2026, 12, 8))
    with pytest.raises(ValueError):
        charge(1, 1, date(2026, 12, 9))


def test_purchase_does_not_exist(client):
    with pytest.raises(ValueError):
        charge(99, 1, date(2026, 12, 8))


def test_instalment_does_not_exist(client):
    with pytest.raises(ValueError):
        charge(1, 4, date(2026, 12, 8))


# endpoints


def test_post_fee(client):
    response = add_fee(client)
    assert response.status_code == 201
    assert response.json()["amount"] == "7.50"


def test_post_fee_not_late(client):
    response = add_fee(client, instalment=2)
    assert response.status_code == 400


def test_list_fees(client):
    add_fee(client)
    assert len(client.get("/api/fees/").json()) == 1


def test_get_fee(client):
    add_fee(client)
    assert client.get("/api/fees/1").status_code == 200
    assert client.get("/api/fees/99").status_code == 404


def test_update_fee(client):
    add_fee(client)
    response = client.put("/api/fees/1", json={"amount": "2.50"})
    assert response.status_code == 200
    assert response.json()["amount"] == "2.50"


def test_update_fee_negative(client):
    add_fee(client)
    response = client.put("/api/fees/1", json={"amount": "-1.00"})
    assert response.status_code == 422


def test_delete_fee(client):
    add_fee(client)
    assert client.delete("/api/fees/1").status_code == 204
    assert client.get("/api/fees/1").status_code == 404