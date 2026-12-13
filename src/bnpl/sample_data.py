"""Fill the app with demo data by calling its HTTP API.

Owner: Justin Van Vuren (shared job: database and sample data).

The script only uses the POST endpoints, never the database directly, so every
module's validation runs and the database assigns the ids. It adds three
providers, a handful of purchases, payments for some of the instalments that
are already due (the rest stay overdue), one late fee, a reminders check and an
overview snapshot. All dates are relative to today, so the demo always shows a
mix of paid, overdue and upcoming instalments.

If the API already has purchases, the script adds nothing, so running it twice
doesn't duplicate data. Pass --force to add the data anyway.

Run it with:

    uv run python -m bnpl.sample_data                      (default API: http://localhost:8000)
    uv run python -m bnpl.sample_data --api https://<live-api-url>
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta

DEFAULT_API = "http://localhost:8000"

PROVIDERS = [
    {
        "name": "Klarna",
        "instalments": 4,
        "interval_days": 14,
        "late_fee_rule": "fixed fee per missed instalment",
        "fixed_fee": "7.00",
    },
    {
        "name": "Afterpay",
        "instalments": 4,
        "interval_days": 14,
        "late_fee_rule": "fixed fee once the instalment is late",
        "fixed_fee": "5.00",
    },
    {
        "name": "PayPal Pay in 3",
        "instalments": 3,
        "interval_days": 30,
        "late_fee_rule": "no fee, but late payments are reported",
        "fixed_fee": "0.00",
    },
]

# merchant, provider, total, days ago it was bought, instalments to pay
PURCHASES = [
    ("Zalando", "Klarna", "89.99", 40, 2),
    ("IKEA", "PayPal Pay in 3", "240.00", 35, 1),
    ("Nike", "Afterpay", "59.50", 20, 2),
    ("MediaMarkt", "Klarna", "149.00", 10, 1),
    ("Zara", "Afterpay", "120.00", 3, 0),
]


def call(api: str, method: str, path: str, body: dict | None = None):
    """Send one request and return the JSON answer. Exits on an HTTP error."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        api.rstrip("/") + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request) as response:
            text = response.read().decode()
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read().decode()).get("detail")
        except ValueError, AttributeError:
            detail = error.reason
        sys.exit(f"{method} {path} failed: {error.code} {detail}")
    except urllib.error.URLError as error:
        sys.exit(f"{method} {path} failed: can't reach {api} ({error.reason})")
    return json.loads(text) if text else None


def add_providers(api: str) -> int:
    """Posts the sample providers whose name isn't there yet (case ignored)."""
    existing = {p["name"].casefold() for p in call(api, "GET", "/api/providers/")}
    added = 0
    for provider in PROVIDERS:
        if provider["name"].casefold() in existing:
            print(f"Provider {provider['name']} already exists: skipped.")
            continue
        call(api, "POST", "/api/providers/", provider)
        added += 1
    return added


def add_purchases(api: str, today: date) -> list[tuple[dict, int]]:
    """Posts the purchases. Returns each answer with how many instalments to pay."""
    rules = {p["name"]: p for p in PROVIDERS}
    added = []
    for merchant, provider, total, days_ago, to_pay in PURCHASES:
        bought = today - timedelta(days=days_ago)
        body = {
            "merchant": merchant,
            "provider": provider,
            "total": total,
            "purchase_date": bought.isoformat(),
            "count": rules[provider]["instalments"],
            "interval_days": rules[provider]["interval_days"],
            "first_due": bought.isoformat(),
        }
        added.append((call(api, "POST", "/api/purchases/", body), to_pay))
    return added


def add_payments(api: str, purchases: list[tuple[dict, int]], today: date) -> int:
    """Pays the first instalments of each purchase, but only ones already due."""
    count = 0
    for purchase, to_pay in purchases:
        for instalment in purchase["instalments"][:to_pay]:
            if date.fromisoformat(instalment["due_date"]) > today:
                break
            body = {
                "purchase_id": purchase["id"],
                "instalment_number": instalment["number"],
                "amount": instalment["amount"],
                "paid_on": instalment["due_date"],
            }
            call(api, "POST", "/api/schedule/", body)
            count += 1
    return count


def add_late_fee(api: str, purchases: list[tuple[dict, int]], today: date) -> int:
    """Charges one late fee, for the first overdue instalment that is unpaid."""
    for purchase, to_pay in purchases:
        for instalment in purchase["instalments"][to_pay:]:
            if date.fromisoformat(instalment["due_date"]) < today:
                body = {
                    "purchase_id": purchase["id"],
                    "instalment_number": instalment["number"],
                    "checked_on": today.isoformat(),
                }
                call(api, "POST", "/api/fees/", body)
                return 1
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill the BNPL API with demo data.")
    parser.add_argument("--api", default=DEFAULT_API, help="base URL of the API")
    parser.add_argument(
        "--force", action="store_true", help="add the data even if there is some"
    )
    args = parser.parse_args()

    if call(args.api, "GET", "/api/purchases/") and not args.force:
        print("The API already has purchases: nothing added. Use --force to add more.")
        return

    today = date.today()
    providers = add_providers(args.api)
    purchases = add_purchases(args.api, today)
    payments = add_payments(args.api, purchases, today)
    fees = add_late_fee(args.api, purchases, today)
    reminders = call(args.api, "POST", "/api/reminders/", {})
    call(args.api, "POST", "/api/overview/", {})

    print(f"Sample data added to {args.api}:")
    print(f"  {providers} providers")
    print(f"  {len(purchases)} purchases")
    print(f"  {payments} payments")
    print(f"  {fees} late fee")
    print(f"  {len(reminders)} reminders and 1 overview snapshot")


if __name__ == "__main__":
    main()
