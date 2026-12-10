"""Articles 298 and 299 separation pay, and the RA 7641 22.5-day retirement formula.

One month pay is the monthly rate. One-half month under Articles 298 and 299 is
half of that rate, and not less than one month. Retirement is a different
formula: daily basic rate times 22.5 times credited years. COLA is inside the
separation base by the chair's reading and outside the retirement rate.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from nexthrph.money import ZERO, centavo, money, require_non_negative
from nexthrph.rates import daily_and_hourly
from nexthrph.readings import reading_ids
from nexthrph.service import age_on, credited_years

_ONE_MONTH = frozenset(
	{
		"Installation of labor-saving devices",
		"Redundancy",
		"Impossible reinstatement",
	}
)
_HALF_MONTH = frozenset(
	{
		"Retrenchment",
		"Closure or cessation",
		"Disease",
	}
)
_NO_STATUTE = frozenset(
	{
		"Just cause",
		"Resignation",
		"End of project",
		"End of fixed term",
		"End of season",
	}
)


@dataclass(frozen=True)
class SeparationResult:
	amount: Decimal
	component: str | None
	tax_applicable: bool
	credited_years: int
	monthly_rate: Decimal
	readings: tuple[str, ...]
	note: str


@dataclass(frozen=True)
class RetirementResult:
	amount: Decimal
	formula_amount: Decimal
	component: str | None
	credited_years: int
	daily_rate: Decimal
	eligible: bool | None
	readings: tuple[str, ...]
	note: str


def separation_pay(
	*,
	ground: str,
	date_of_joining: date,
	separation_date: date,
	monthly_basic: object,
	regular_allowances: object = 0,
	cola: object = 0,
	include_allowances: bool = True,
	include_cola: bool = True,
	closure_due_to_serious_losses: bool = False,
	policy_amount: object = None,
) -> SeparationResult:
	"""Statutory separation pay, or a policy amount on the component the ground uses.

	``Retirement`` is rejected here. Use ``retirement_pay``. Just cause does not
	accept an equitable amount; that is not a system rule.
	"""
	if ground == "Retirement":
		raise ValueError("Use retirement_pay for Retirement. Do not route it through SEP_PAY.")
	if ground == "Just cause" and policy_amount not in (None, 0, Decimal(0)):
		raise ValueError("Equitable separation pay on just cause is not a system rule.")

	basic = require_non_negative(money(monthly_basic), "monthly_basic")
	allowances = require_non_negative(money(regular_allowances), "regular_allowances")
	cola_amount = require_non_negative(money(cola), "cola")
	rate = basic
	if include_allowances:
		rate += allowances
	if include_cola:
		rate += cola_amount
	years = credited_years(date_of_joining, separation_date)
	readings = ["SERVICE_FRACTION_MONTHS", "SEPARATION_HALF_MONTH_IS_NOT_22_5"]
	if include_cola or include_allowances:
		readings.append("SEPARATION_COLA_INCLUDED")

	if ground in _ONE_MONTH:
		per_year = rate
		amount = max(rate, per_year * years)
		return _statutory(amount, years, rate, readings, "SEP_PAY", False, "One month pay per credited year, and not less than one month.")
	if ground in _HALF_MONTH:
		if ground == "Closure or cessation":
			readings.append("CLOSURE_SERIOUS_LOSSES")
			if closure_due_to_serious_losses:
				return _statutory(
					ZERO,
					years,
					rate,
					readings,
					None,
					False,
					"Closure due to serious losses has no separation pay in this calculator.",
				)
		per_year = rate / Decimal(2)
		amount = max(rate, per_year * years)
		return _statutory(
			amount,
			years,
			rate,
			readings,
			"SEP_PAY",
			False,
			"One-half month pay per credited year, and not less than one month.",
		)
	if ground == "Death":
		readings.append("DEATH_IS_NOT_ARTICLE_298")
		if policy_amount is None:
			return _statutory(
				ZERO,
				years,
				rate,
				readings,
				None,
				False,
				"Death is not an Article 298 ground. Pass policy_amount to book an excluded payment on SEP_PAY.",
			)
		paid = require_non_negative(money(policy_amount), "policy_amount")
		return _statutory(paid, years, rate, readings, "SEP_PAY", False, "Policy payment on death, excluded from gross income.")
	if ground in _NO_STATUTE:
		if policy_amount is None:
			return _statutory(
				ZERO,
				years,
				rate,
				readings,
				None,
				False,
				"No statutory separation pay. A company plan is policy_amount on SEP_TX.",
			)
		paid = require_non_negative(money(policy_amount), "policy_amount")
		return _statutory(
			paid,
			years,
			rate,
			readings,
			"SEP_TX",
			True,
			"Policy payment. It is taxable unless counsel classifies it under NIRC section 32(B)(6).",
		)
	raise ValueError(f"Unknown separation ground: {ground}")


def retirement_pay(
	*,
	date_of_joining: date,
	retirement_date: date,
	pay_basis: str = "Monthly-paid",
	monthly_basic: object = None,
	daily_rate: object = None,
	eemr_factor: int = 365,
	date_of_birth: date | None = None,
	covered_by_ra_7641: bool = True,
) -> RetirementResult:
	"""``daily basic rate × 22.5 × credited years``.

	22.5 days is 15 days plus 5 days of service incentive leave plus 2.5 days
	of 13th-month pay. COLA is not part of the rate. Optional retirement is at
	60 with at least five credited years. Compulsory retirement is at 65.
	A richer plan is not calculated here; compare ``formula_amount`` with the plan
	and pay the higher figure as ``RET_PAY``.
	"""
	daily, _hourly = daily_and_hourly(
		pay_basis=pay_basis,
		monthly_basic=monthly_basic,
		daily_rate=daily_rate,
		eemr_factor=eemr_factor,
	)
	years = credited_years(date_of_joining, retirement_date)
	formula = centavo(daily * Decimal("22.5") * Decimal(years))
	readings = [
		"SERVICE_FRACTION_MONTHS",
		"RETIREMENT_ALLOWANCES_EXCLUDED",
		"RETIREMENT_SERVICE_FRACTION",
		"SEPARATION_HALF_MONTH_IS_NOT_22_5",
	]
	if not covered_by_ra_7641:
		return RetirementResult(
			amount=ZERO,
			formula_amount=formula,
			component=None,
			credited_years=years,
			daily_rate=centavo(daily),
			eligible=False,
			readings=reading_ids(*readings),
			note="The establishment is outside RA 7641. Government, and retail, service, or agricultural establishments regularly employing not more than ten, are excluded.",
		)
	eligible, note = _retirement_eligibility(date_of_birth, retirement_date, years)
	if eligible is False:
		return RetirementResult(
			amount=ZERO,
			formula_amount=formula,
			component=None,
			credited_years=years,
			daily_rate=centavo(daily),
			eligible=False,
			readings=reading_ids(*readings),
			note=note,
		)
	pay_note = note if eligible is None else "RA 7641 minimum. A plan or CBA may pay more and must not pay less."
	if eligible is None:
		pay_note = note
	return RetirementResult(
		amount=formula,
		formula_amount=formula,
		component="RET_PAY" if formula != 0 else None,
		credited_years=years,
		daily_rate=centavo(daily),
		eligible=eligible,
		readings=reading_ids(*readings),
		note=pay_note,
	)


def _retirement_eligibility(
	date_of_birth: date | None,
	retirement_date: date,
	years: int,
) -> tuple[bool | None, str]:
	if date_of_birth is None:
		return None, "Age was not supplied, so optional-at-60 and compulsory-at-65 were not tested. formula_amount is the statutory figure."
	age = age_on(date_of_birth, retirement_date)
	if age >= 65:
		return True, "Compulsory retirement age. The five-year optional test does not apply."
	if age >= 60 and years >= 5:
		return True, "Optional retirement: age 60 or over with at least five credited years."
	if age >= 60:
		return False, "Optional retirement needs at least five credited years of service."
	return False, "RA 7641 optional retirement starts at 60. A richer plan is an employer amount, not this formula."


def _statutory(
	amount: Decimal,
	years: int,
	rate: Decimal,
	readings: list[str],
	component: str | None,
	tax_applicable: bool,
	note: str,
) -> SeparationResult:
	rounded = centavo(amount)
	return SeparationResult(
		amount=rounded,
		component=component if rounded != 0 else None,
		tax_applicable=tax_applicable if rounded != 0 else False,
		credited_years=years,
		monthly_rate=centavo(rate),
		readings=reading_ids(*readings),
		note=note,
	)
