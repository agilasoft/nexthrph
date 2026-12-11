"""PhilHealth and Pag-IBIG premiums from the company fields the employer transcribes.

Blank fields raise. A blank rate is not zero, and this module does not ship a
peso floor, a peso ceiling, or a percent. SSS remains a row lookup.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from nexthrph.employer_choices import (
	PHILHEALTH_FULL_MONTH,
	PHILHEALTH_GUIDE,
	STATUTORY_SECOND_CUTOFF,
	assert_statutory_timing,
)
from nexthrph.money import ZERO, centavo, money, require_non_negative
from nexthrph.sss_lookup import classify_cutoff


@dataclass(frozen=True)
class PremiumShares:
	base: Decimal
	premium: Decimal
	employee_share: Decimal
	employer_share: Decimal
	note: str

	def on_cutoff(
		self,
		*,
		period_start: date,
		period_end: date,
		final_pay: bool = False,
		timing: str = STATUTORY_SECOND_CUTOFF,
	) -> "PremiumShares":
		"""Full monthly shares on the second cutoff, a monthly slip, or final pay.

		The first cutoff of a continuing employee books nothing: premium and both
		shares are zero, so adding the two cutoffs counts the month once. The
		rates still have to be present: a blank policy raises before this returns
		zeros.
		"""
		assert_statutory_timing(timing)
		cutoff = classify_cutoff(period_start, period_end)
		if cutoff == "first" and not final_pay:
			return PremiumShares(
				base=self.base,
				premium=ZERO,
				employee_share=ZERO,
				employer_share=ZERO,
				note=(
					"The first bimonthly cutoff does not deduct this premium. "
					"Book the full month on the second cutoff."
				),
			)
		return self


def philhealth_premium(
	*,
	monthly_basic: object,
	premium_rate: object,
	income_floor: object,
	income_ceiling: object,
	equal_sharing: bool = True,
	employee_share_percent: object = None,
	partial_month: str = PHILHEALTH_FULL_MONTH,
	stated_monthly_basic: object = None,
	days_worked: object = None,
) -> PremiumShares:
	"""Premium on monthly basic, bounded by the transcribed floor and ceiling.

	``premium_rate`` is in percent points, the way a Frappe Percent field stores
	it: 5 means five percent. ``days_worked`` is accepted and is not applied.
	The employer share is returned beside the employee share. It is not deducted
	from the employee.
	"""
	_require_policy(
		(
			("phic_premium_rate", premium_rate),
			("phic_income_floor", income_floor),
			("phic_income_ceiling", income_ceiling),
		),
		"PhilHealth",
	)
	if partial_month == PHILHEALTH_FULL_MONTH:
		base_input = monthly_basic
	elif partial_month == PHILHEALTH_GUIDE:
		if stated_monthly_basic is None:
			raise ValueError(
				"Official table missing: the partial-month PhilHealth base is the amount "
				"the current employer guide states. Pass it as stated_monthly_basic. "
				"Payment-day proration is not calculated."
			)
		base_input = stated_monthly_basic
	else:
		raise ValueError(
			"PhilHealth partial-month policy must be Full monthly basic or "
			"Method stated in the employer guide."
		)
	if base_input is None:
		raise ValueError("PhilHealth needs the monthly basic salary.")
	floor = require_non_negative(money(income_floor), "phic_income_floor")
	ceiling = require_non_negative(money(income_ceiling), "phic_income_ceiling")
	if ceiling < floor:
		raise ValueError("PhilHealth income ceiling is below the income floor.")
	raw = require_non_negative(money(base_input), "monthly basic")
	base = min(max(raw, floor), ceiling)
	rate = require_non_negative(money(premium_rate), "phic_premium_rate")
	premium = centavo(base * rate / Decimal(100))
	if equal_sharing:
		employee = centavo(premium / 2)
	else:
		if employee_share_percent is None:
			raise ValueError(
				"Official table missing: PhilHealth equal sharing is off and the "
				"employee share of the premium was not transcribed."
			)
		share = require_non_negative(money(employee_share_percent), "employee share percent")
		if share > 100:
			raise ValueError("employee share percent cannot exceed 100.")
		employee = centavo(premium * share / Decimal(100))
	employer = centavo(premium - employee)
	note = (
		"PhilHealth premium is the transcribed rate times monthly basic, "
		"bounded by the transcribed floor and ceiling."
	)
	if days_worked is not None:
		note += " Days worked were supplied and were not applied."
	if not equal_sharing:
		note += " Sharing follows the transcribed employee share of the premium."
	return PremiumShares(
		base=centavo(base),
		premium=premium,
		employee_share=employee,
		employer_share=employer,
		note=note,
	)


def pagibig_premium(
	*,
	fund_salary: object,
	employee_rate_low: object,
	employee_rate_high: object,
	employer_rate: object,
	fund_salary_threshold: object,
	maximum_fund_salary: object,
) -> PremiumShares:
	"""Employee and employer shares from the transcribed HDMF fields.

	Rates are percent points. The employee rate is the low band when fund salary
	is at or below the threshold, and the high band above it. The comparison uses
	fund salary before the maximum-fund-salary cap. The cap then limits the amount
	the rates multiply. The employer share is not deducted from the employee.
	"""
	_require_policy(
		(
			("hdmf_ee_rate_low", employee_rate_low),
			("hdmf_ee_rate_high", employee_rate_high),
			("hdmf_er_rate", employer_rate),
			("hdmf_fund_salary_threshold", fund_salary_threshold),
			("hdmf_max_fund_salary", maximum_fund_salary),
		),
		"Pag-IBIG",
	)
	if fund_salary is None:
		raise ValueError("Pag-IBIG needs the fund salary.")
	salary = require_non_negative(money(fund_salary), "fund salary")
	threshold = require_non_negative(money(fund_salary_threshold), "hdmf_fund_salary_threshold")
	cap = require_non_negative(money(maximum_fund_salary), "hdmf_max_fund_salary")
	low = require_non_negative(money(employee_rate_low), "hdmf_ee_rate_low")
	high = require_non_negative(money(employee_rate_high), "hdmf_ee_rate_high")
	employer_percent = require_non_negative(money(employer_rate), "hdmf_er_rate")
	employee_percent = low if salary <= threshold else high
	base = min(salary, cap)
	employee = centavo(base * employee_percent / Decimal(100))
	employer = centavo(base * employer_percent / Decimal(100))
	return PremiumShares(
		base=centavo(base),
		premium=centavo(employee + employer),
		employee_share=employee,
		employer_share=employer,
		note=(
			"Pag-IBIG shares use the transcribed rate band and the maximum fund salary. "
			"The employer share is not an employee deduction."
		),
	)


def _require_policy(fields: tuple[tuple[str, object], ...], agency: str) -> None:
	missing = [name for name, value in fields if value is None or value == ""]
	if missing:
		raise ValueError(
			f"Official table missing: {agency} policy fields are blank ({', '.join(missing)}). "
			"Paste the current issuance. Blank is not zero."
		)
