from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import bnpl.db as db
from bnpl.api import create_app
from bnpl.schedule.service import purchase_status, record_payment

# Zara, 120 in 3 instalments of 40: due 1 Dec, 31 Dec and 30 Jan
ZARA = {
    "merchant": "Zara",
    "provider": "Klarna",
    "total": "120.00",
    "purchase_date": "2026-12-01",
    "count": 3,
    "interval_days": 30,
    "first_due": "2026-12-01",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    # a fresh database for each test, with the Zara purchase in it
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(db, "engine", engine)
    with TestClient(create_app()) as client:
        client.post("/api/purchases/", json=ZARA)
        yield client
    engine.dispose()


def add_payment(client, purchase=1, instalment=1, day="2026-12-01"):
    payment = {
        "purchase_id": purchase,
        "instalment_number": instalment,
        "amount": "40.00",
        "paid_on": day,
    }
    return client.post("/api/schedule/", json=payment)


# logic


def pay(purchase, instalment, day):
    with Session(db.engine, expire_on_commit=False) as session:
        return record_payment(session, purchase, instalment, Decimal("40.00"), day)


def status(purchase, day):
    with Session(db.engine, expire_on_commit=False) as session:
        return purchase_status(session, purchase, day)


def test_paid_overdue_open(client):
    pay(1, 1, date(2026, 12, 1))
    result = status(1, date(2027, 1, 5))
    assert [i.status for i in result.instalments] == ["paid", "overdue", "open"]
    assert result.instalments[0].paid_on == date(2026, 12, 1)
    assert result.instalments[1].paid_on is None
    assert result.paid == Decimal("40.00")
    assert result.overdue == Decimal("40.00")
    assert result.outstanding == Decimal("80.00")


def test_due_day_is_not_overdue(client):
    pay(1, 1, date(2026, 12, 1))
    result = status(1, date(2026, 12, 31))
    assert result.instalments[1].status == "open"
    assert result.overdue == Decimal("0.00")


def test_status_purchase_does_not_exist(client):
    with pytest.raises(ValueError):
        status(99, date(2027, 1, 5))


def test_no_double_payment(client):
    pay(1, 1, date(2026, 12, 1))
    with pytest.raises(ValueError):
        pay(1, 1, date(2026, 12, 2))


# endpoints


def test_post_payment(client):
    response = add_payment(client)
    assert response.status_code == 201
    assert response.json()["amount"] == "40.00"


def test_post_payment_unknown_purchase(client):
    assert add_payment(client, purchase=99).status_code == 400


def test_post_payment_instalment_out_of_range(client):
    assert add_payment(client, instalment=4).status_code == 400


def test_post_payment_twice(client):
    add_payment(client)
    assert add_payment(client).status_code == 400


def test_list_payments(client):
    add_payment(client)
    assert len(client.get("/api/schedule/").json()) == 1


def test_get_payment(client):
    add_payment(client)
    assert client.get("/api/schedule/1").status_code == 200
    assert client.get("/api/schedule/99").status_code == 404


def test_update_payment(client):
    add_payment(client)
    body = {
        "purchase_id": 1,
        "instalment_number": 1,
        "amount": "40.00",
        "paid_on": "2026-12-02",
    }
    response = client.put("/api/schedule/1", json=body)
    assert response.status_code == 200
    assert response.json()["paid_on"] == "2026-12-02"


def test_update_payment_onto_paid_instalment(client):
    add_payment(client, instalment=1)
    add_payment(client, instalment=2)
    body = {
        "purchase_id": 1,
        "instalment_number": 1,
        "amount": "40.00",
        "paid_on": "2026-12-31",
    }
    assert client.put("/api/schedule/2", json=body).status_code == 400


def test_update_missing_payment(client):
    body = {
        "purchase_id": 1,
        "instalment_number": 1,
        "amount": "40.00",
        "paid_on": "2026-12-01",
    }
    assert client.put("/api/schedule/99", json=body).status_code == 404


def test_delete_payment(client):
    add_payment(client)
    assert client.delete("/api/schedule/1").status_code == 204
    assert client.get("/api/schedule/1").status_code == 404


def test_status_endpoint(client):
    add_payment(client)
    response = client.get("/api/schedule/status/1", params={"on": "2027-01-05"})
    assert response.status_code == 200
    body = response.json()
    assert [i["status"] for i in body["instalments"]] == ["paid", "overdue", "open"]
    assert body["outstanding"] == "80.00"


def test_status_unknown_purchase(client):
    assert client.get("/api/schedule/status/99").status_code == 404
