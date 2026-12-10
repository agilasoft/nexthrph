"""Bimonthly basic pay, and the tax-period count Frappe HR actually uses.

Cash. The structure formula is evaluated first. ``base`` is the monthly amount
on the Salary Structure Assignment. Depends on Payment Days then multiplies by
``payment_days / total_working_days`` of the slip. Those days are the cutoff,
not the calendar month, so a full 1st–15th or 16th–end period has ratio 1.
Bimonthly structures therefore use ``base / 2``. A full cutoff pays half the
monthly assignment. Do not also divide by payment days in the formula.

Tax. ``get_period_factor`` does not give Bimonthly a fixed 24. Monthly payroll
counts calendar months (``get_exact_month_diff``). Every other frequency,
including Bimonthly and Fortnightly, uses the slip's own length:

    sub_periods = payroll_period_days / salary_days

``salary_days`` is ``end_date - start_date + 1``, so a cutoff of 13, 14, 15,
or 16 days is a different multiplier. Future structured earnings repeat this
slip's full-period amount ``round(remaining_sub_periods) - 1`` times. A fully
paid cutoff therefore does not annualize to a year of ``base``. No BIR
bracket is stored here. December and separation annualization stay custom code.
"""

from __future__ import annotations

from datetime import date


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


def inclusive_days(start: date, end: date) -> int:
	"""``date_diff(end, start) + 1``, the length HRMS calls salary days."""
	if end < start:
		raise ValueError("end is before start")
	return (end - start).days + 1


def monthly_tax_periods(period_end: date, period_start: date) -> int:
	"""``get_exact_month_diff`` for a Monthly structure.

	The salary slip calls ``get_period_factor`` without the payment-days flag,
	so Monthly uses this month count. Bimonthly does not.
	"""
	diff = (period_end.year - period_start.year) * 12 + period_end.month - period_start.month
	if period_end.day >= period_start.day:
		diff += 1
	return diff


def tax_sub_periods(payroll_period_days: int, salary_days: int) -> float:
	"""Bimonthly and fortnightly branch of ``get_period_factor``.

	``payroll_period_days`` is the inclusive length of the Payroll Period.
	``salary_days`` is the inclusive length of this slip. A 365-day year and a
	14-day slip is the 365/14 fortnightly case. A bimonthly cutoff uses 13 to
	16 instead of a fixed 14 or a fixed 24.
	"""
	if payroll_period_days <= 0 or salary_days <= 0:
		raise ValueError("payroll_period_days and salary_days must be positive")
	return payroll_period_days / salary_days


def projected_structured_taxable(
	period_amount: float,
	payroll_period_days: int,
	salary_days: int,
	*,
	remaining_days: int | None = None,
) -> float:
	"""Structured earnings one fully paid slip contributes to the annual projection.

	The current period counts as ``period_amount`` when payment days equal
	working days. Future periods copy that amount ``round(remaining_sub_periods) - 1``
	times, which is ``period_amount * round(remaining_days / salary_days)``.
	``remaining_days`` runs from the slip start through the payroll period end.
	It equals ``payroll_period_days`` when the slip starts on the period start.
	"""
	if remaining_days is None:
		remaining_days = payroll_period_days
	remaining = tax_sub_periods(remaining_days, salary_days)
	return period_amount * round(remaining)
