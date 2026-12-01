"""Alerts for instalments that are due soon or overdue.

Owner: Máximo Beras-Goico.

Purchases computes each instalment's due date and schedule records which
instalments are paid. This module looks at the unpaid instalments on a given
day and writes one reminder for each that is overdue, due that day, or due
within the next few days. It produces the reminder text; sending it (email,
push) is out of scope.
"""

from bnpl.reminders.service import (
    DUE_SOON,
    DUE_TODAY,
    OVERDUE,
    Reminder,
    find_reminders,
    reminder_message,
)

__all__ = [
    "DUE_SOON",
    "DUE_TODAY",
    "OVERDUE",
    "Reminder",
    "find_reminders",
    "reminder_message",
]
