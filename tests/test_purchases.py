from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import bnpl.db as db
from bnpl.db import get_session
from bnpl.fees.tables import LateFeeRow
from bnpl.purchases import Instalment, due_dates, record_purchase, split_amount
from bnpl.purchases.router import (
    PurchaseIn,
    create_purchase,
    delete_purchase,
    get_purchase,
    list_purchases,
    update_purchase,
)
from bnpl.reminders.tables import ReminderRow
from bnpl.schedule.tables import PaymentRow


def test_split_even_amount():
    assert split_amount(Decimal("90.00"), 3) == [Decimal("30.00")] * 3


def test_split_puts_leftover_cents_first():
    assert split_amount(Decimal("100.00"), 3) == [
        Decimal("33.34"),
        Decimal("33.33"),
        Decimal("33.33"),
    ]


def test_split_always_adds_up_to_the_total():
    for total in ["0.01", "0.05", "19.99", "100.00", "1234.57"]:
        for count in range(1, 7):
            parts = split_amount(Decimal(total), count)
            assert sum(parts) == Decimal(total)
            assert all(p == p.quantize(Decimal("0.01")) for p in parts)


@pytest.mark.parametrize(
    ("total", "count"),
    [("0", 3), ("-10.00", 3), ("10.005", 3), ("10.00", 0)],
)
def test_split_rejects_invalid_input(total, count):
    with pytest.raises(ValueError):
        split_amount(Decimal(total), count)


def test_due_dates_every_two_weeks():
    assert due_dates(date(2026, 12, 1), 4, 14) == [
        date(2026, 12, 1),
        date(2026, 12, 15),
        date(2026, 12, 29),
        date(2027, 1, 12),
    ]


def test_due_dates_reject_zero_interval():
    with pytest.raises(ValueError):
        due_dates(date(2026, 12, 1), 3, 0)


def test_record_purchase_first_instalment_on_purchase_day():
    purchase = record_purchase(
        merchant=" Zalando ",
        provider="Klarna",
        total=Decimal("100.00"),
        purchase_date=date(2026, 11, 25),
        count=3,
        interval_days=30,
    )
    assert purchase.merchant == "Zalando"
    assert purchase.instalments == (
        Instalment(1, date(2026, 11, 25), Decimal("33.34")),
        Instalment(2, date(2026, 12, 25), Decimal("33.33")),
        Instalment(3, date(2027, 1, 24), Decimal("33.33")),
    )


def test_record_purchase_with_later_first_due_date():
    purchase = record_purchase(
        merchant="IKEA",
        provider="PayPal Pay in 3",
        total=Decimal("60.00"),
        purchase_date=date(2026, 11, 25),
        count=3,
        interval_days=30,
        first_due=date(2026, 12, 25),
    )
    assert [i.due_date for i in purchase.instalments][0] == date(2026, 12, 25)


def test_record_purchase_rejects_first_due_before_purchase():
    with pytest.raises(ValueError):
        record_purchase(
            "IKEA",
            "Klarna",
            Decimal("60.00"),
            date(2026, 11, 25),
            3,
            30,
            first_due=date(2026, 11, 1),
        )


def test_record_purchase_rejects_empty_merchant():
    with pytest.raises(ValueError):
        record_purchase("  ", "Klarna", Decimal("60.00"), date(2026, 11, 25), 3, 30)


# The endpoints: create, list, get one, update and delete.


@pytest.fixture
def temp_engine(tmp_path, monkeypatch):
    test_engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(db, "engine", test_engine)
    db.create_tables()
    yield test_engine
    test_engine.dispose()


def _call(route, *args):
    dependency = get_session()
    session = next(dependency)
    try:
        return route(*args, session)
    finally:
        dependency.close()


def _purchase_in(**changes) -> PurchaseIn:
    body = {
        "merchant": "Zalando",
        "provider": "Klarna",
        "total": "100.00",
        "purchase_date": "2026-11-25",
        "count": 3,
        "interval_days": 30,
    }
    body.update(changes)
    return PurchaseIn(**body)


def test_get_one_purchase(temp_engine):
    created = _call(create_purchase, _purchase_in())
    found = _call(get_purchase, created.id)
    assert found == created
    assert [i.amount for i in found.instalments] == [
        Decimal("33.34"),
        Decimal("33.33"),
        Decimal("33.33"),
    ]


def test_get_one_purchase_that_does_not_exist(temp_engine):
    with pytest.raises(HTTPException) as error:
        _call(get_purchase, 99)
    assert error.value.status_code == 404


def test_update_replaces_the_purchase_and_recomputes_instalments(temp_engine):
    created = _call(create_purchase, _purchase_in())
    updated = _call(
        update_purchase,
        created.id,
        _purchase_in(merchant="IKEA", total="90.00", count=2),
    )
    assert updated.id == created.id
    assert updated.merchant == "IKEA"
    assert updated.total == Decimal("90.00")
    assert [i.amount for i in updated.instalments] == [Decimal("45.00")] * 2
    assert _call(get_purchase, created.id) == updated
    assert _call(list_purchases) == [updated]


@pytest.mark.parametrize(
    "changes",
    [
        {"total": "-1.00"},
        {"merchant": "  "},
        {"first_due": "2026-11-01"},
    ],
)
def test_update_has_the_same_validation_as_create(temp_engine, changes):
    created = _call(create_purchase, _purchase_in())
    with pytest.raises(HTTPException) as error:
        _call(update_purchase, created.id, _purchase_in(**changes))
    assert error.value.status_code == 400
    assert _call(get_purchase, created.id) == created


def test_update_a_purchase_that_does_not_exist(temp_engine):
    with pytest.raises(HTTPException) as error:
        _call(update_purchase, 99, _purchase_in())
    assert error.value.status_code == 404


def test_delete_removes_the_purchase_and_what_refers_to_it(temp_engine):
    deleted = _call(create_purchase, _purchase_in())
    kept = _call(create_purchase, _purchase_in(merchant="IKEA"))
    with Session(temp_engine) as session:
        for purchase_id in (deleted.id, kept.id):
            session.add(
                PaymentRow(
                    purchase_id=purchase_id,
                    instalment_number=1,
                    amount=Decimal("33.34"),
                    paid_on=date(2026, 11, 25),
                )
            )
            session.add(
                LateFeeRow(
                    purchase_id=purchase_id,
                    instalment_number=2,
                    days_late=3,
                    amount=Decimal("5.00"),
                    checked_on=date(2026, 12, 28),
                )
            )
            session.add(
                ReminderRow(
                    purchase_id=purchase_id,
                    instalment_number=2,
                    due_date=date(2026, 12, 25),
                    amount=Decimal("33.33"),
                    status="due soon",
                    days=3,
                    message="reminder",
                    reminded_on=date(2026, 12, 22),
                )
            )
        session.commit()

    assert _call(delete_purchase, deleted.id) is None

    with pytest.raises(HTTPException) as error:
        _call(get_purchase, deleted.id)
    assert error.value.status_code == 404
    assert [p.id for p in _call(list_purchases)] == [kept.id]
    with Session(temp_engine) as session:
        for related in (PaymentRow, LateFeeRow, ReminderRow):
            left = session.scalars(select(related.purchase_id)).all()
            assert left == [kept.id]


def test_delete_a_purchase_that_does_not_exist(temp_engine):
    with pytest.raises(HTTPException) as error:
        _call(delete_purchase, 99)
    assert error.value.status_code == 404
