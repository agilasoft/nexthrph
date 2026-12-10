"""13th-month pay from submitted salary slips. One-twelfth of basic earned in the calendar year.

The basket amount is an argument. This module does not assume a peso ceiling.
COLA, overtime, premiums, night differential, holiday pay, and unused-leave cash
stay out of the numerator unless the caller names them in ``integrated_components``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from nexthrph.money import ZERO, centavo, money, require_non_negative
from nexthrph.readings import reading_ids
from nexthrph.service import served_at_least_one_month

BASIC = frozenset({"BASIC", "BASIC_MWE"})
NEVER = frozenset(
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
		"COLA",
		"COLA_MWE",
		"TH13",
		"TH13_TX",
		"SEP_PAY",
		"SEP_TX",
		"RET_PAY",
		"VL_DM",
	}
)
_MWE_NEVER = frozenset(name + "_MWE" for name in NEVER if not name.endswith("_MWE"))


@dataclass(frozen=True)
class EarningLine:
	abbreviation: str
	amount: object
	tax_applicable: bool = False


@dataclass(frozen=True)
class SlipSlice:
	start: date
	end: date
	submitted: bool
	earnings: tuple[EarningLine, ...] | list[EarningLine] = field(default_factory=tuple)


@dataclass(frozen=True)
class ThirteenthResult:
	basic_earned: Decimal
	thirteenth_due: Decimal
	already_paid: Decimal
	tranche: Decimal
	th13: Decimal | None
	th13_tx: Decimal | None
	overpayment: Decimal
	readings: tuple[str, ...]
	note: str


@dataclass(frozen=True)
class BasketRow:
	employee: str
	thirteenth_nontaxable: Decimal
	thirteenth_taxable: Decimal
	other_benefits: Decimal
	basket: Decimal | None
	remainder: Decimal | None


def thirteenth_month_pay(
	slips: list[SlipSlice],
	*,
	rank_for_13th: str,
	year: int,
	basket_amount: object = None,
	other_benefits_in_basket: object = 0,
	integrated_components: frozenset[str] | set[str] = frozenset(),
	managerial_policy_grant: bool = False,
	additional_installments: object = 0,
	service_start: date | None = None,
	service_end: date | None = None,
) -> ThirteenthResult:
	"""Sum basic on submitted slips for ``year``, divide by twelve, and split the unpaid balance.

	``basket_amount`` blank leaves ``th13`` and ``th13_tx`` unset. The due amount
	is still returned. Do not mark the whole 13th month taxable or non-taxable
	in place of the basket. ``additional_installments`` is 13th-month cash already
	paid outside the slips. It reduces the unpaid tranche and uses up the same
	exclusion room as ``TH13`` already on a slip.
	"""
	if rank_for_13th not in ("Rank-and-file", "Managerial"):
		raise ValueError("rank_for_13th must be Rank-and-file or Managerial.")
	readings = ["THIRTEENTH_ONE_MONTH_TEST", "COLA_NOT_IN_THIRTEENTH"]
	if rank_for_13th == "Managerial" and not managerial_policy_grant:
		return ThirteenthResult(
			basic_earned=ZERO,
			thirteenth_due=ZERO,
			already_paid=ZERO,
			tranche=ZERO,
			th13=ZERO,
			th13_tx=ZERO,
			overpayment=ZERO,
			readings=reading_ids(*readings),
			note="Managerial employees are outside mandatory 13th-month pay. Set managerial_policy_grant when a policy pays them.",
		)

	if service_start is not None and service_end is not None:
		window_start = max(service_start, date(year, 1, 1))
		window_end = min(service_end, date(year, 12, 31))
		if not served_at_least_one_month(window_start, window_end):
			return ThirteenthResult(
				basic_earned=ZERO,
				thirteenth_due=ZERO,
				already_paid=ZERO,
				tranche=ZERO,
				th13=ZERO,
				th13_tx=ZERO,
				overpayment=ZERO,
				readings=reading_ids(*readings),
				note="Service in the calendar year is under one month, so mandatory 13th-month pay is not due.",
			)

	basic = Decimal(0)
	paid_nontaxable = Decimal(0)
	paid_taxable = Decimal(0)
	for slip in slips:
		if not slip.submitted:
			continue
		if slip.start.year != year or slip.end.year != year:
			raise ValueError("A slip that crosses a calendar year has to be split before 13th-month pay is computed.")
		for line in slip.earnings:
			amount = money(line.amount)
			abbr = line.abbreviation
			if abbr in ("TH13",):
				paid_nontaxable += amount
			elif abbr == "TH13_TX":
				paid_taxable += amount
			elif abbr in BASIC or abbr in integrated_components:
				basic += amount
			elif abbr in NEVER or abbr in _MWE_NEVER:
				continue
	basic = require_non_negative(basic, "basic earned")
	due = centavo(basic / Decimal(12))
	installments = require_non_negative(money(additional_installments), "additional_installments")
	already = centavo(paid_nontaxable + paid_taxable + installments)
	tranche = centavo(due - already)
	if tranche < 0:
		return ThirteenthResult(
			basic_earned=centavo(basic),
			thirteenth_due=due,
			already_paid=already,
			tranche=ZERO,
			th13=ZERO,
			th13_tx=ZERO,
			overpayment=centavo(-tranche),
			readings=reading_ids(*readings),
			note="Installments already exceed one-twelfth of basic. The December tranche does not pay a further amount.",
		)

	if basket_amount is None:
		readings.append("BASKET_NOT_ASSUMED")
		return ThirteenthResult(
			basic_earned=centavo(basic),
			thirteenth_due=due,
			already_paid=already,
			tranche=tranche,
			th13=None,
			th13_tx=None,
			overpayment=ZERO,
			readings=reading_ids(*readings),
			note="The exclusion basket is not transcribed. The due amount is not split into TH13 and TH13_TX.",
		)

	basket = require_non_negative(money(basket_amount), "basket_amount")
	others = require_non_negative(money(other_benefits_in_basket), "other_benefits_in_basket")
	# An installment paid outside the slips already used exclusion room. Count it
	# with TH13 already on a slip. Do not assume a peso ceiling; the basket argument is the ceiling.
	consumed = others + paid_nontaxable + installments
	remaining = basket - consumed
	if remaining < 0:
		remaining = Decimal(0)
	nontaxable = centavo(min(tranche, remaining))
	taxable = centavo(tranche - nontaxable)
	return ThirteenthResult(
		basic_earned=centavo(basic),
		thirteenth_due=due,
		already_paid=already,
		tranche=tranche,
		th13=nontaxable,
		th13_tx=taxable,
		overpayment=ZERO,
		readings=reading_ids("COLA_NOT_IN_THIRTEENTH", "THIRTEENTH_ONE_MONTH_TEST"),
		note="TH13 is the portion that still fits the remaining basket. TH13_TX is the excess. Neither is an SSS, PhilHealth, or Pag-IBIG base.",
	)


def basket_utilization(
	*,
	employee: str,
	thirteenth_nontaxable: object,
	thirteenth_taxable: object,
	other_benefits: object,
	basket_amount: object = None,
) -> BasketRow:
	"""Year-to-date basket row. A blank basket leaves the remainder unset."""
	nontaxable = require_non_negative(money(thirteenth_nontaxable), "thirteenth_nontaxable")
	taxable = require_non_negative(money(thirteenth_taxable), "thirteenth_taxable")
	others = require_non_negative(money(other_benefits), "other_benefits")
	if basket_amount is None:
		return BasketRow(employee, centavo(nontaxable), centavo(taxable), centavo(others), None, None)
	basket = require_non_negative(money(basket_amount), "basket_amount")
	remainder = basket - nontaxable - others
	return BasketRow(
		employee,
		centavo(nontaxable),
		centavo(taxable),
		centavo(others),
		centavo(basket),
		centavo(remainder),
	)
