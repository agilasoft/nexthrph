"""SSS shares from a schedule the employer transcribed. No row is invented here.

An empty schedule raises. The lookup returns the matching row's own figures.
It does not multiply compensation by a rate.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import calendar
from decimal import Decimal

from nexthrph.employer_choices import STATUTORY_SECOND_CUTOFF, assert_statutory_timing
from nexthrph.money import ZERO, money, require_non_negative
from nexthrph.readings import reading_ids
from nexthrph.thirteenth import EarningLine

_BASIC = frozenset({"BASIC", "BASIC_MWE"})
_OVERTIME = frozenset(
	{
		"OT_ORD",
		"OT_RD",
		"OT_RH",
		"ND",
		"PREM_RD",
		"PREM_SND",
		"PREM_SND_RD",
		"PREM_RH",
		"HOL_UNW",
		"HOL_DBL",
		"OT_ORD_MWE",
		"OT_RD_MWE",
		"OT_RH_MWE",
		"ND_MWE",
		"PREM_RD_MWE",
		"PREM_SND_MWE",
		"PREM_SND_RD_MWE",
		"PREM_RH_MWE",
		"HOL_UNW_MWE",
		"HOL_DBL_MWE",
	}
)
_NEVER = frozenset({"TH13", "TH13_TX", "SEP_PAY", "SEP_TX", "RET_PAY"})


@dataclass(frozen=True)
class SSSRow:
	compensation_from: object
	compensation_to: object
	monthly_salary_credit: object
	employee_share: object
	employer_share: object
	ec: object
	mpf_employee: object = None
	mpf_employer: object = None


@dataclass(frozen=True)
class SSSShares:
	compensation: Decimal
	monthly_salary_credit: Decimal
	employee_share: Decimal
	employer_share: Decimal
	ec: Decimal
	mpf_employee: Decimal | None
	mpf_employer: Decimal | None
	components: dict[str, Decimal]
	readings: tuple[str, ...]
	note: str


def compensation_for_msc(
	lines: list[EarningLine],
	*,
	include_overtime: bool = False,
	extra_components: frozenset[str] | set[str] = frozenset(),
) -> Decimal:
	"""Basic only, unless the SSS guide on file says otherwise.

	``include_overtime`` follows Company ``sss_compensation_includes_ot``, which
	ships unchecked. 13th-month pay is never compensation for this lookup.
	"""
	total = Decimal(0)
	for line in lines:
		if line.abbreviation in _NEVER:
			continue
		if line.abbreviation in _BASIC or line.abbreviation in extra_components:
			total += money(line.amount)
		elif include_overtime and line.abbreviation in _OVERTIME:
			total += money(line.amount)
	return require_non_negative(total, "SSS compensation")


def lookup_sss_shares(
	compensation: object,
	rows: list[SSSRow],
	*,
	include_overtime: bool = False,
) -> SSSShares:
	"""Return the official row that contains ``compensation``.

	``include_overtime`` is recorded as the O14 reading. It does not change a
	compensation figure the caller has already built; use ``compensation_for_msc``
	for that.
	"""
	if not rows:
		raise ValueError(
			"Official table missing: PH SSS Contribution Schedule has no rows. "
			"Paste the schedule from sss.gov.ph. This lookup does not compute a percent of basic."
		)
	amount = require_non_negative(money(compensation), "compensation")
	matches = [row for row in rows if _contains(row, amount)]
	if len(matches) != 1:
		raise ValueError(
			f"SSS compensation {amount} matched {len(matches)} rows. "
			"The transcribed schedule needs one range per compensation amount, with no gaps and no overlaps."
		)
	row = matches[0]
	employee = money(row.employee_share)
	employer = money(row.employer_share)
	ec = money(row.ec)
	mpf_employee = None if row.mpf_employee is None else money(row.mpf_employee)
	mpf_employer = None if row.mpf_employer is None else money(row.mpf_employer)
	components = {
		"SSS_EE": employee,
		"SSS_ER": employer,
		"SSS_EC": ec,
	}
	if mpf_employee is not None:
		components["SSS_MPF_EE"] = mpf_employee
	if mpf_employer is not None:
		components["SSS_MPF_ER"] = mpf_employer
	note = "Amounts are the transcribed row. EC is employer-only and is not an employee deduction."
	if include_overtime:
		note += " The caller included overtime in the compensation figure."
	return SSSShares(
		compensation=amount,
		monthly_salary_credit=money(row.monthly_salary_credit),
		employee_share=employee,
		employer_share=employer,
		ec=ec,
		mpf_employee=mpf_employee,
		mpf_employer=mpf_employer,
		components=components,
		readings=reading_ids("SSS_COMPENSATION_BASIC_ONLY"),
		note=note,
	)


def sss_shares_for_cutoff(
	compensation: object,
	rows: list[SSSRow],
	*,
	period_start: date,
	period_end: date,
	include_overtime: bool = False,
	final_pay: bool = False,
	timing: str = STATUTORY_SECOND_CUTOFF,
) -> SSSShares:
	"""Full monthly shares on the second cutoff, on a monthly slip, or on final pay.

	Nothing is booked on the first cutoff of a continuing employee. A separation
	slip that ends before the 16th is the last slip of the month, so ``final_pay``
	books the full month there instead of waiting for a cutoff that will not run.
	A 50/50 split is refused rather than halved.
	"""
	assert_statutory_timing(timing)
	shares = lookup_sss_shares(compensation, rows, include_overtime=include_overtime)
	cutoff = classify_cutoff(period_start, period_end)
	if cutoff == "first" and not final_pay:
		return SSSShares(
			compensation=shares.compensation,
			monthly_salary_credit=shares.monthly_salary_credit,
			employee_share=ZERO,
			employer_share=ZERO,
			ec=ZERO,
			mpf_employee=ZERO if shares.mpf_employee is not None else None,
			mpf_employer=ZERO if shares.mpf_employer is not None else None,
			components={},
			readings=shares.readings,
			note="The first bimonthly cutoff does not deduct SSS. Book the full month on the second cutoff.",
		)
	return shares


def classify_cutoff(period_start: date, period_end: date) -> str:
	if period_end < period_start:
		raise ValueError("period end is before period start")
	if period_start.year != period_end.year or period_start.month != period_end.month:
		raise ValueError("A statutory cutoff must stay inside one calendar month.")
	last_day = calendar.monthrange(period_start.year, period_start.month)[1]
	if period_start.day == 1 and period_end.day == last_day:
		return "monthly"
	if period_end.day <= 15:
		return "first"
	if period_start.day >= 16:
		return "second"
	raise ValueError("The period is neither a 1st–15th cutoff, a 16th–end cutoff, nor a full month.")


def _contains(row: SSSRow, compensation: Decimal) -> bool:
	start = money(row.compensation_from)
	if compensation < start:
		return False
	# A blank Currency ceiling is stored as 0. That 0 is the open top row, not a band that ends at zero.
	if row.compensation_to is None or money(row.compensation_to) == 0:
		return True
	return compensation <= money(row.compensation_to)
