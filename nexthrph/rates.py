"""Daily and hourly basic rates. Premiums use this rate and are not folded back into it."""

from __future__ import annotations

from decimal import Decimal

from nexthrph.money import money, require_non_negative


def daily_and_hourly(
	*,
	pay_basis: str,
	monthly_basic: object = None,
	daily_rate: object = None,
	eemr_factor: int = 365,
) -> tuple[Decimal, Decimal]:
	"""Return ``(daily_rate, hourly_rate)``.

	Monthly-paid: ``(monthly basic × 12 / eemr_factor) / 8``.
	Daily-paid: ``daily rate / 8``.
	``eemr_factor`` defaults to 365, the handbook guide for monthly-paid staff.
	Refresh it each January. COLA is not part of this rate unless the caller
	has already put it inside ``monthly_basic``.
	"""
	if pay_basis == "Monthly-paid":
		if monthly_basic is None:
			raise ValueError("Monthly-paid premium math needs monthly_basic.")
		basic = require_non_negative(money(monthly_basic), "monthly_basic")
		if eemr_factor <= 0:
			raise ValueError("eemr_factor must be positive.")
		daily = basic * Decimal(12) / Decimal(eemr_factor)
	elif pay_basis == "Daily-paid":
		if daily_rate is None:
			raise ValueError("Daily-paid premium math needs daily_rate.")
		daily = require_non_negative(money(daily_rate), "daily_rate")
	else:
		raise ValueError("pay_basis must be Monthly-paid or Daily-paid.")
	return daily, daily / Decimal(8)
