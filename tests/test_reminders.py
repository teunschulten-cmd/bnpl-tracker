from datetime import date
from decimal import Decimal
from typing import get_args

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine

import bnpl.db as db
from bnpl.api import create_app
from bnpl.db import get_session
from bnpl.purchases import record_purchase
from bnpl.purchases.router import PurchaseIn, create_purchase
from bnpl.reminders import (
    DUE_SOON,
    DUE_TODAY,
    OVERDUE,
    find_reminders,
    reminder_message,
)
from bnpl.reminders.router import (
    ReminderCheckIn,
    ReminderUpdateIn,
    SessionDep,
    create_reminders_for_day,
    delete_one_reminder,
    get_one_reminder,
    list_all_reminders,
    update_one_reminder,
)
from bnpl.schedule.router import PaymentIn, create_payment

# Zalando, 100.00 with Klarna in 3: due 2026-11-25, 2026-12-25, 2027-01-24.
ZALANDO = record_purchase(
    merchant="Zalando",
    provider="Klarna",
    total=Decimal("100.00"),
    purchase_date=date(2026, 11, 25),
    count=3,
    interval_days=30,
)


def _statuses(reminders):
    return [(r.instalment_number, r.status, r.days) for r in reminders]


def test_an_instalment_due_within_the_window_is_due_soon():
    reminders = find_reminders({1: ZALANDO}, [(1, 1)], date(2026, 12, 22), 7)
    assert _statuses(reminders) == [(2, DUE_SOON, 3)]
    assert reminders[0].amount == Decimal("33.33")
    assert reminders[0].message == (
        "Zalando (Klarna): instalment 2 of 3, 33.33, is due in 3 days (2026-12-25)."
    )


def test_an_instalment_due_on_the_last_day_of_the_window_is_included():
    reminders = find_reminders({1: ZALANDO}, [(1, 1)], date(2026, 12, 18), 7)
    assert _statuses(reminders) == [(2, DUE_SOON, 7)]


def test_an_instalment_due_after_the_window_gets_no_reminder():
    assert find_reminders({1: ZALANDO}, [(1, 1)], date(2026, 12, 17), 7) == []


def test_an_instalment_due_today():
    reminders = find_reminders({1: ZALANDO}, [], date(2026, 11, 25), 0)
    assert _statuses(reminders) == [(1, DUE_TODAY, 0)]
    assert reminders[0].message == (
        "Zalando (Klarna): instalment 1 of 3, 33.34, is due today (2026-11-25)."
    )


def test_an_unpaid_instalment_after_its_due_date_is_overdue():
    reminders = find_reminders({1: ZALANDO}, [], date(2026, 12, 1), 7)
    assert _statuses(reminders) == [(1, OVERDUE, 6)]
    assert reminders[0].message == (
        "Zalando (Klarna): instalment 1 of 3, 33.34, is 6 days overdue "
        "(it was due on 2026-11-25)."
    )


def test_one_day_is_singular():
    assert reminder_message(ZALANDO, 1, OVERDUE, 1).endswith(
        "is 1 day overdue (it was due on 2026-11-25)."
    )
    assert "is due in 1 day " in reminder_message(ZALANDO, 2, DUE_SOON, 1)


def test_a_paid_instalment_gets_no_reminder():
    assert find_reminders({1: ZALANDO}, [(1, 1)], date(2026, 12, 1), 7) == []


def test_reminders_across_purchases_are_sorted_by_due_date():
    ikea = record_purchase(
        merchant="IKEA",
        provider="PayPal Pay in 3",
        total=Decimal("60.00"),
        purchase_date=date(2026, 11, 20),
        count=3,
        interval_days=30,
    )
    # IKEA is due 2026-11-20 and 2026-12-20; Zalando 2026-11-25 and 2026-12-25.
    reminders = find_reminders({1: ZALANDO, 2: ikea}, [], date(2026, 12, 20), 7)
    assert [(r.purchase_id, r.instalment_number, r.status) for r in reminders] == [
        (2, 1, OVERDUE),
        (1, 1, OVERDUE),
        (2, 2, DUE_TODAY),
        (1, 2, DUE_SOON),
    ]


def test_a_negative_window_is_refused():
    with pytest.raises(ValueError):
        find_reminders({1: ZALANDO}, [], date(2026, 12, 1), -1)


def test_reminder_routes_are_included_and_depend_on_get_session():
    app = create_app()
    assert app.url_path_for("list_all_reminders") == "/api/reminders/"
    assert app.url_path_for("create_reminders_for_day") == "/api/reminders/"
    assert get_args(SessionDep)[1].dependency is get_session
    assert create_reminders_for_day.__annotations__["session"] is SessionDep
    assert list_all_reminders.__annotations__["session"] is SessionDep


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


def test_post_writes_reminders_from_purchases_and_payments(temp_engine):
    _call(
        create_purchase,
        PurchaseIn(
            merchant="Zalando",
            provider="Klarna",
            total=Decimal("100.00"),
            purchase_date=date(2026, 11, 25),
            count=3,
            interval_days=30,
        ),
    )
    _call(
        create_payment,
        PaymentIn(
            purchase_id=1,
            instalment_number=1,
            amount=Decimal("33.34"),
            paid_on=date(2026, 11, 25),
        ),
    )

    check = ReminderCheckIn(today=date(2026, 12, 22), within_days=7)
    created = _call(create_reminders_for_day, check)
    assert [(r.id, r.instalment_number, r.status, r.days) for r in created] == [
        (1, 2, DUE_SOON, 3)
    ]
    assert created[0].model_dump(mode="json")["amount"] == "33.33"

    # Checking again on the same day writes nothing new.
    assert _call(create_reminders_for_day, check) == []

    # A new day writes a new reminder for the same instalment.
    later = ReminderCheckIn(today=date(2026, 12, 27), within_days=7)
    assert _call(create_reminders_for_day, later)[0].status == OVERDUE

    listed = _call(list_all_reminders)
    assert [(r.reminded_on, r.status, r.days) for r in listed] == [
        (date(2026, 12, 22), DUE_SOON, 3),
        (date(2026, 12, 27), OVERDUE, 2),
    ]
    assert listed[0].amount == Decimal("33.33")
    assert temp_engine.pool.checkedout() == 0


def test_post_with_no_purchases_writes_nothing(temp_engine):
    assert _call(create_reminders_for_day, ReminderCheckIn()) == []
    assert _call(list_all_reminders) == []


def _zalando_with_reminder():
    """Zalando with instalment 1 paid, and one due-soon reminder on 2026-12-22."""
    _call(
        create_purchase,
        PurchaseIn(
            merchant="Zalando",
            provider="Klarna",
            total=Decimal("100.00"),
            purchase_date=date(2026, 11, 25),
            count=3,
            interval_days=30,
        ),
    )
    _call(
        create_payment,
        PaymentIn(
            purchase_id=1,
            instalment_number=1,
            amount=Decimal("33.34"),
            paid_on=date(2026, 11, 25),
        ),
    )
    check = ReminderCheckIn(today=date(2026, 12, 22), within_days=7)
    return _call(create_reminders_for_day, check)[0]


def test_get_one_reminder(temp_engine):
    created = _zalando_with_reminder()
    assert _call(get_one_reminder, created.id) == created


def test_put_moves_a_reminder_and_works_out_its_status_again(temp_engine):
    created = _zalando_with_reminder()
    body = ReminderUpdateIn(reminded_on=date(2026, 12, 27))
    moved = _call(update_one_reminder, created.id, body)
    assert (moved.id, moved.reminded_on, moved.status, moved.days) == (
        created.id,
        date(2026, 12, 27),
        OVERDUE,
        2,
    )
    assert moved.message.endswith("is 2 days overdue (it was due on 2026-12-25).")
    assert _call(get_one_reminder, created.id) == moved


def test_put_refuses_a_day_that_already_has_a_reminder(temp_engine):
    created = _zalando_with_reminder()
    later = ReminderCheckIn(today=date(2026, 12, 27), within_days=7)
    _call(create_reminders_for_day, later)
    body = ReminderUpdateIn(reminded_on=date(2026, 12, 27))
    with pytest.raises(HTTPException) as error:
        _call(update_one_reminder, created.id, body)
    assert error.value.status_code == 400


def test_put_refuses_an_instalment_that_is_paid_by_now(temp_engine):
    created = _zalando_with_reminder()
    _call(
        create_payment,
        PaymentIn(
            purchase_id=1,
            instalment_number=2,
            amount=Decimal("33.33"),
            paid_on=date(2026, 12, 23),
        ),
    )
    body = ReminderUpdateIn(reminded_on=date(2026, 12, 24))
    with pytest.raises(HTTPException) as error:
        _call(update_one_reminder, created.id, body)
    assert error.value.status_code == 400


def test_delete_removes_a_reminder(temp_engine):
    created = _zalando_with_reminder()
    _call(delete_one_reminder, created.id)
    assert _call(list_all_reminders) == []


@pytest.mark.parametrize(
    ("route", "args"),
    [
        (get_one_reminder, ()),
        (update_one_reminder, (ReminderUpdateIn(reminded_on=date(2026, 12, 1)),)),
        (delete_one_reminder, ()),
    ],
)
def test_a_missing_reminder_is_404(temp_engine, route, args):
    with pytest.raises(HTTPException) as error:
        _call(route, 99, *args)
    assert error.value.status_code == 404
