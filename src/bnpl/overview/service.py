"""Total debt per provider and per month.

Owner: Apollo Brown.

Pure calculations, with no database access: the router reads the purchases
and payments, turns them into unpaid instalments, and this module adds them
up. Every amount is a Decimal in whole cents, never a float, so it can be
stored with the shared Money type (bnpl.db.Money).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bnpl.purchases.service import Purchase

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class OpenInstalment:
    """One instalment that has not been paid yet."""

    provider: str
    due_date: date
    amount: Decimal


@dataclass(frozen=True)
class Snapshot:
    """The debt still owed on one day, in total, per provider and per month."""

    taken_on: date
    total_outstanding: Decimal
    by_provider: dict[str, Decimal]
    by_month: dict[str, Decimal]


def unpaid_instalments(
    purchase: Purchase, paid_numbers: Iterable[int]
) -> list[OpenInstalment]:
    """The instalments of `purchase` whose number is not in `paid_numbers`."""
    paid = set(paid_numbers)
    return [
        OpenInstalment(purchase.provider, i.due_date, i.amount)
        for i in purchase.instalments
        if i.number not in paid
    ]


def _check_amount(amount: Decimal) -> None:
    if not isinstance(amount, Decimal):
        raise TypeError(f"amounts must be Decimal, not {type(amount).__name__}")
    if amount < 0:
        raise ValueError(f"an amount can't be negative: {amount}")
    if amount != amount.quantize(CENT):
        raise ValueError(f"{amount} has fractions of a cent")


def debt_by_provider(instalments: Iterable[OpenInstalment]) -> dict[str, Decimal]:
    """The unpaid amount per provider, sorted by provider name."""
    totals: dict[str, Decimal] = {}
    for i in instalments:
        _check_amount(i.amount)
        totals[i.provider] = totals.get(i.provider, ZERO) + i.amount
    return dict(sorted(totals.items()))


def debt_by_month(instalments: Iterable[OpenInstalment]) -> dict[str, Decimal]:
    """The unpaid amount per due month ("YYYY-MM"), in date order."""
    totals: dict[str, Decimal] = {}
    for i in instalments:
        _check_amount(i.amount)
        month = i.due_date.strftime("%Y-%m")
        totals[month] = totals.get(month, ZERO) + i.amount
    return dict(sorted(totals.items()))


def total_outstanding(
    by_provider: Mapping[str, Decimal], by_month: Mapping[str, Decimal]
) -> Decimal:
    """The total debt, checked against both breakdowns.

    The same unpaid instalments are added up per provider and per month, so
    both breakdowns must give the same total. If they don't, the data is
    inconsistent and a ValueError is raised instead of storing a wrong total.
    """
    for amount in (*by_provider.values(), *by_month.values()):
        _check_amount(amount)
    for month in by_month:
        date.fromisoformat(f"{month}-01")  # raises ValueError if not YYYY-MM
    provider_total = sum(by_provider.values(), ZERO)
    month_total = sum(by_month.values(), ZERO)
    if provider_total != month_total:
        raise ValueError(
            f"per provider adds up to {provider_total} but per month adds up "
            f"to {month_total}"
        )
    return provider_total


def build_snapshot(
    instalments: Iterable[OpenInstalment], taken_on: date
) -> Snapshot:
    """A snapshot of the debt in `instalments` on `taken_on`."""
    items = list(instalments)
    by_provider = debt_by_provider(items)
    by_month = debt_by_month(items)
    return Snapshot(
        taken_on=taken_on,
        total_outstanding=total_outstanding(by_provider, by_month),
        by_provider=by_provider,
        by_month=by_month,
    )
