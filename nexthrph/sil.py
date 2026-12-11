"""Service incentive leave accrual.

The leave type still grants five days after 365 days. This function is the
amount the officer books. Anniversary grant is the package default. Proportionate
accrual is months in the year divided by 12, times the annual days, and on
separation it adds unused prior-year leave.
"""

from __future__ import annotations

from decimal import Decimal

from nexthrph.employer_choices import SIL_ANNIVERSARY, SIL_PROPORTIONATE
from nexthrph.money import money, require_non_negative


def accrued_service_incentive_leave(
	*,
	accrual: str = SIL_ANNIVERSARY,
	completed_service_days: int,
	months_in_year: object = None,
	unused_prior_year_days: object = 0,
	annual_days: object = 5,
	on_separation: bool = False,
) -> Decimal:
	"""Days to recognize for the current calendar year.

	``annual_days`` defaults to five, the Article 95 grant on the leave type.
	A fraction of a month is not rounded up. Pass the month count the officer is using.
	"""
	if completed_service_days < 0:
		raise ValueError("completed service days cannot be negative.")
	grant = require_non_negative(money(annual_days), "annual SIL days")
	prior = require_non_negative(money(unused_prior_year_days), "unused prior-year SIL")
	if accrual == SIL_ANNIVERSARY:
		current = grant if completed_service_days >= 365 else Decimal(0)
	elif accrual == SIL_PROPORTIONATE:
		if completed_service_days < 365 and not on_separation:
			return Decimal(0)
		if months_in_year is None or months_in_year == "":
			raise ValueError(
				"Proportionate service incentive leave needs the months of service in the year."
			)
		months = require_non_negative(money(months_in_year), "months in the year")
		if months > 12:
			raise ValueError("Months in the separation year cannot exceed 12.")
		current = months / Decimal(12) * grant
	else:
		raise ValueError("SIL accrual must be Anniversary grant or Proportionate.")
	if on_separation:
		return current + prior
	return current
