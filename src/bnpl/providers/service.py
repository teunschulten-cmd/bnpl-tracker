
"""Calculations for BNPL providers."""

def calculate_plan_duration(instalments: int, interval_days: int) -> int:
    """Calculate the days between the first and last instalment."""
    return (instalments - 1) * interval_days
