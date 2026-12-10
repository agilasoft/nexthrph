"""Bimonthly basic pay, matching Frappe HR's salary slip.

The structure formula is evaluated first. ``base`` is the monthly amount on the
Salary Structure Assignment. Depends on Payment Days then multiplies by
``payment_days / total_working_days`` of the slip. Those days are the cutoff,
not the calendar month, so a full 1st–15th or 16th–end period has ratio 1.

Bimonthly structures therefore use ``base / 2``. A full cutoff pays half the
monthly assignment, and absence still scales that half. Frappe annualizes a
bimonthly slip across 24 periods (``PERIODS_PER_YEAR`` in Salary Structure
Assignment), so half a month projects to twelve months of salary.

Do not also divide by payment days in the formula. The component flag already
does that, and a second division would prorate twice.
"""

from __future__ import annotations

PERIODS_PER_YEAR = {
	"Monthly": 12,
	"Bimonthly": 24,
}


def basic_pay_formula(payroll_frequency: str) -> str:
	if payroll_frequency == "Bimonthly":
		return "base / 2"
	if payroll_frequency == "Monthly":
		return "base"
	raise ValueError(f"Unsupported payroll frequency: {payroll_frequency}")


def formula_amount(monthly_base: float, payroll_frequency: str) -> float:
	"""Amount the structure formula returns before payment-day scaling."""
	if payroll_frequency == "Bimonthly":
		return monthly_base / 2
	if payroll_frequency == "Monthly":
		return monthly_base
	raise ValueError(f"Unsupported payroll frequency: {payroll_frequency}")


def amount_after_payment_days(
	evaluated_amount: float,
	payment_days: float,
	total_working_days: int,
	*,
	depends_on_payment_days: bool = True,
) -> float:
	"""Apply Frappe's Depends on Payment Days step once.

	``get_amount_based_on_payment_days`` uses the formula result (stored as the
	slip row's default amount) times ``payment_days / total_working_days``.
	"""
	if total_working_days <= 0:
		raise ValueError("total_working_days must be positive")
	if not depends_on_payment_days:
		return evaluated_amount
	return evaluated_amount * payment_days / total_working_days


def annualized_from_period(period_amount: float, payroll_frequency: str) -> float:
	"""Project one full period across the frequency, as the tax engine does."""
	try:
		periods = PERIODS_PER_YEAR[payroll_frequency]
	except KeyError as exc:
		raise ValueError(f"Unsupported payroll frequency: {payroll_frequency}") from exc
	return period_amount * periods
