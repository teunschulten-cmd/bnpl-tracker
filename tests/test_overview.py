from datetime import date  # days for the snapshots
from decimal import Decimal  # money in the pure tests

import pytest  # fixtures and pytest.raises
from fastapi.testclient import TestClient  # calls the API without a server
from sqlalchemy import create_engine  # a throwaway database per test

import bnpl.db as db  # so we can swap the engine for the test one
from bnpl.api import create_app  # the one FastAPI app
from bnpl.overview.service import OpenInstalment, build_snapshot  # the pure maths

# Zara, 120 with Klarna in 3 instalments of 40: due 1 Dec, 31 Dec and 30 Jan
ZARA = {  # the same purchase test_schedule.py uses
    "merchant": "Zara",  # the shop
    "provider": "Klarna",  # the BNPL provider
    "total": "120.00",  # full price
    "purchase_date": "2026-12-01",  # day bought
    "count": 3,  # 3 instalments
    "interval_days": 30,  # 30 days apart
    "first_due": "2026-12-01",  # first one due the same day
}  # end of Zara

# Nike, 60 with Afterpay in 2 instalments of 30: due 5 Dec and 4 Jan
NIKE = {  # a second provider, so the breakdown has two keys
    "merchant": "Nike",  # the shop
    "provider": "Afterpay",  # the other provider
    "total": "60.00",  # full price
    "purchase_date": "2026-12-05",  # day bought
    "count": 2,  # 2 instalments
    "interval_days": 30,  # 30 days apart
    "first_due": "2026-12-05",  # first one due the same day
}  # end of Nike


@pytest.fixture  # pytest runs this before each test that asks for client
def client(tmp_path, monkeypatch):  # same setup as test_schedule.py
    # a fresh database for each test, with Zara and Nike in it
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")  # temp SQLite file
    monkeypatch.setattr(db, "engine", engine)  # point the app at it
    with TestClient(create_app()) as client:  # starts the app, creates tables
        client.post("/api/purchases/", json=ZARA)  # purchase 1
        client.post("/api/purchases/", json=NIKE)  # purchase 2
        yield client  # hand it to the test
    engine.dispose()  # close the connections after the test


def pay(client, purchase, instalment, amount):  # helper: mark one instalment paid
    payment = {  # body for Justin's schedule endpoint
        "purchase_id": purchase,  # which purchase
        "instalment_number": instalment,  # which instalment
        "amount": amount,  # how much was paid
        "paid_on": "2026-12-10",  # the day it was paid
    }  # end of the body
    return client.post("/api/schedule/", json=payment)  # store the payment


def add_snapshot(client, day="2026-12-13"):  # helper: POST a snapshot
    return client.post("/api/overview/", json={"taken_on": day})  # create one


# the maths, no database


def test_build_snapshot_adds_up_per_provider_and_month():  # pure calculation
    items = [  # three unpaid instalments
        OpenInstalment("Klarna", date(2026, 12, 31), Decimal("40.00")),  # Dec
        OpenInstalment("Klarna", date(2027, 1, 30), Decimal("40.00")),  # Jan
        OpenInstalment("Afterpay", date(2027, 1, 4), Decimal("30.00")),  # Jan
    ]  # end of the list
    snap = build_snapshot(items, date(2026, 12, 13))  # do the maths
    assert snap.total_outstanding == Decimal("110.00")  # 40 + 40 + 30
    assert snap.by_provider == {  # per provider
        "Afterpay": Decimal("30.00"),  # Nike's one left
        "Klarna": Decimal("80.00"),  # Zara's two left
    }  # end of the expected dict
    # December 40, January 70, in date order
    assert snap.by_month == {"2026-12": Decimal("40.00"), "2027-01": Decimal("70.00")}


def test_build_snapshot_refuses_negative_amounts():  # bad data is rejected
    items = [OpenInstalment("Klarna", date(2026, 12, 31), Decimal("-1.00"))]  # bad
    with pytest.raises(ValueError):  # it must raise
        build_snapshot(items, date(2026, 12, 13))  # try it


# endpoints, across purchases, schedule and overview


def test_post_snapshot_combines_purchases_and_payments(client):  # end to end
    pay(client, 1, 1, "40.00")  # Zara instalment 1 paid
    pay(client, 2, 1, "30.00")  # Nike instalment 1 paid
    response = add_snapshot(client)  # work out what is left
    assert response.status_code == 201  # created
    body = response.json()  # the snapshot
    assert body["total_outstanding"] == "110.00"  # 180 bought, 70 paid
    assert body["by_provider"] == {"Afterpay": "30.00", "Klarna": "80.00"}  # providers
    assert body["by_month"] == {"2026-12": "40.00", "2027-01": "70.00"}  # per month


def test_post_snapshot_with_no_purchases_paid(client):  # nothing paid yet
    body = add_snapshot(client).json()  # snapshot straight away
    assert body["total_outstanding"] == "180.00"  # everything is still owed


def test_post_snapshot_defaults_to_today(client):  # taken_on left out
    body = client.post("/api/overview/", json={}).json()  # no day sent
    assert body["taken_on"] == date.today().isoformat()  # today is used


def test_list_snapshots(client):  # GET the list
    add_snapshot(client)  # one
    add_snapshot(client, "2026-12-14")  # two
    days = [s["taken_on"] for s in client.get("/api/overview/").json()]  # their days
    assert days == ["2026-12-13", "2026-12-14"]  # oldest first


def test_get_snapshot(client):  # GET one
    add_snapshot(client)  # make snapshot 1
    response = client.get("/api/overview/1")  # read it
    assert response.status_code == 200  # found
    assert response.json()["id"] == 1  # the right one


def test_put_works_the_snapshot_out_again(client):  # PUT recalculates
    add_snapshot(client)  # 180 owed
    pay(client, 1, 1, "40.00")  # now pay 40
    response = client.put("/api/overview/1", json={"taken_on": "2026-12-14"})  # redo it
    assert response.status_code == 200  # updated
    body = response.json()  # the new numbers
    assert body["id"] == 1  # same snapshot, not a new one
    assert body["taken_on"] == "2026-12-14"  # new day
    assert body["total_outstanding"] == "140.00"  # 180 - 40
    assert len(client.get("/api/overview/").json()) == 1  # still only one stored


def test_delete_snapshot(client):  # DELETE
    add_snapshot(client)  # make one
    assert client.delete("/api/overview/1").status_code == 204  # deleted
    assert client.get("/api/overview/1").status_code == 404  # gone
    assert client.get("/api/overview/").json() == []  # list is empty


def test_get_missing_snapshot(client):  # 404 on GET
    assert client.get("/api/overview/99").status_code == 404  # no snapshot 99


def test_put_missing_snapshot(client):  # 404 on PUT
    response = client.put("/api/overview/99", json={"taken_on": "2026-12-13"})  # no 99
    assert response.status_code == 404  # not found


def test_delete_missing_snapshot(client):  # 404 on DELETE
    assert client.delete("/api/overview/99").status_code == 404  # no snapshot 99
