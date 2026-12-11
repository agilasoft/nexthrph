"""Lawful readings the package leaves open, and the reading this code follows.

Each entry is a formula the Labor Code, a DOLE issuance, or the package itself
states in more than one way. ``implemented`` is the reading the calculators use.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Reading:
	id: str
	implemented: str
	other: str


READINGS: tuple[Reading, ...] = (
	Reading(
		id="OT_HOURS_IN_BASIC",
		implemented=(
			"Hours beyond eight are not inside monthly basic, because payment days "
			"do not grow with overtime. The overtime component pays the full statutory "
			"multiple (ordinary 1.25, regular-holiday 2.60, and the other handbook rows)."
		),
		other=(
			"Section 13 also describes the component as the extra slice only "
			"(ordinary 0.25, regular-holiday 2.00 × 0.30). TS3 writes that slice. "
			"Pass overtime_hours_in_basic=True when basic already paid those hours at 1.00."
		),
	),
	Reading(
		id="RH_REST_ON_PREM_RH",
		implemented=(
			"A regular holiday that is also a rest day has no component of its own. "
			"The whole extra, 1.60 daily rates, is booked on PREM_RH so the day totals 260 percent."
		),
		other="A split between PREM_RH at 1.00 and another component for the rest-day stack.",
	),
	Reading(
		id="HOLIDAY_EXCLUSION_KEEPS_REST_DAY",
		implemented=(
			"holiday_pay_covered false drops holiday and special-day premiums. "
			"Rest-day premium and ordinary overtime remain. A holiday that is also a rest day is priced as a rest day."
		),
		other="Treat the small-establishment exclusion as also removing rest-day premium.",
	),
	Reading(
		id="MONTHLY_BASIC_KEEPS_UNWORKED_HOLIDAY",
		implemented=(
			"Monthly-paid basic already contains an unworked regular holiday. "
			"This calculator does not remove that day when the preceding-workday test fails."
		),
		other="Deduct the holiday from monthly basic when the employee was absent on the preceding workday.",
	),
	Reading(
		id="SERVICE_FRACTION_MONTHS",
		implemented=(
			"A remainder of at least six anniversary months is one year. "
			"The count is calendar months between the dates, not a count of 180 days."
		),
		other="Count 180 elapsed days as six months.",
	),
	Reading(
		id="SEPARATION_HALF_MONTH_IS_NOT_22_5",
		implemented=(
			"Article 298 one-half month is half of one month's pay. "
			"The 22.5-day formula is RA 7641 retirement only."
		),
		other="Some readers use 22.5 days as the separation-pay half month.",
	),
	Reading(
		id="SEPARATION_COLA_INCLUDED",
		implemented=(
			"The chair includes regularly received allowances and COLA in the Article 298 and 299 base "
			"unless include_cola or include_allowances is turned off."
		),
		other="Counsel documents that COLA or an allowance is outside the separation base.",
	),
	Reading(
		id="CLOSURE_SERIOUS_LOSSES",
		implemented=(
			"Closure or cessation pays the half-month rate. "
			"Set closure_due_to_serious_losses when the closure is the serious-losses case, which pays nothing here."
		),
		other="The employee select list does not distinguish serious losses, so the default would be wrong for that case.",
	),
	Reading(
		id="DEATH_IS_NOT_ARTICLE_298",
		implemented=(
			"Death has no Article 298 amount. A sum the employer pays because of death is policy_amount on SEP_PAY, "
			"which is the excluded component."
		),
		other="Treat death as an authorized-cause formula.",
	),
	Reading(
		id="RETIREMENT_ALLOWANCES_EXCLUDED",
		implemented=(
			"RA 7641 uses the basic daily rate. COLA is excluded, as the handbook states. "
			"Regular allowances stay out unless the caller adds them to monthly_basic."
		),
		other="The Planters Products allowance reading used for separation pay is also applied to retirement.",
	),
	Reading(
		id="RETIREMENT_SERVICE_FRACTION",
		implemented=(
			"The five-year optional-retirement test uses the same six-month credited year as the pay formula."
		),
		other="Require five full anniversary years, with no six-month round-up, before optional retirement.",
	),
	Reading(
		id="COLA_NOT_IN_THIRTEENTH",
		implemented=(
			"COLA is outside 13th-month basic unless the caller lists it in integrated_components. "
			"O11's default is that COLA is not integrated."
		),
		other="A wage order, CBA, or signed policy integrates COLA into 13th-month basic.",
	),
	Reading(
		id="BASKET_NOT_ASSUMED",
		implemented=(
			"A blank exclusion basket does not split 13th-month pay. "
			"The one-twelfth amount is returned without TH13 and TH13_TX, and no peso ceiling is assumed."
		),
		other="Use the figure quoted in the 2024 handbook. That figure is not copied into this app.",
	),
	Reading(
		id="THIRTEENTH_ONE_MONTH_TEST",
		implemented=(
			"At least one month means one anniversary month or 30 inclusive days inside the calendar year."
		),
		other="Require a full calendar month from the first to the last day, or any day of service at all.",
	),
	Reading(
		id="TAX_BASE_NO_DOUBLE_SUBTRACT",
		implemented=(
			"De minimis within the ceiling and 13th-month pay inside the basket are already outside "
			"tax-applicable earnings, so annualization does not subtract them again. "
			"Pass earnings_are_taxable_components=False to start from gross compensation and subtract them."
		),
		other="Subtract the basket and de minimis from a figure that already excludes them.",
	),
	Reading(
		id="PREVIOUS_EMPLOYER_LINE",
		implemented=(
			"The default annualization figure is the 2316 taxable compensation line "
			"on previous_employer_compensation. Gross compensation is stored on its own "
			"field and is used only when prior_employer_amount_basis is Gross compensation."
		),
		other="Treat the taxable-line field as gross compensation from the same form.",
	),
	Reading(
		id="LOAN_YIELD_ORDER",
		implemented=(
			"Statutory tax and contributions stay. Then OTHER_DED, then CO_LOAN, then HDMF_LOAN, then SSS_LOAN yield, in that order."
		),
		other="O16 can rank company loans, other deductions, and the two agency loans differently. Within a category the package does not specify a split.",
	),
	Reading(
		id="SSS_COMPENSATION_BASIC_ONLY",
		implemented=(
			"The MSC compensation base is BASIC and BASIC_MWE only. "
			"Overtime and premiums are added only when sss_compensation_includes_ot is set. "
			"13th-month pay is never added. COLA and allowances are added only through extra_components."
		),
		other="O14: the current SSS employer guide may include overtime or other items. The inclusion list stays blank until that guide is pasted.",
	),
	Reading(
		id="MWE_ON_EXEMPT_SCHEDULE",
		implemented=(
			"A minimum-wage earner is listed only on the exempt alphalist schedule, even if the employee also separated."
		),
		other="Also place that employee on the terminated schedule.",
	),
	Reading(
		id="UNWORKED_SPECIAL_IS_UNPAID",
		implemented=(
			"An unworked special non-working day has no statutory premium. "
			"Monthly-paid basic already contains the day. Daily-paid pay for that day is policy, not a statutory component."
		),
		other="Pay unworked special days on a daily-paid structure. Set pay_unworked_special and book the returned policy amount outside the statutory components.",
	),
	Reading(
		id="COMPRESSED_WORKWEEK",
		implemented=(
			"ordinary_hours other than 8 is honored for that day only. "
			"The package default remains that hours beyond eight are overtime until the compressed-workweek advisory is confirmed."
		),
		other="Treat a shift longer than eight hours as the normal day without that advisory on file.",
	),
	Reading(
		id="DOUBLE_HOLIDAY_ON_HOL_DBL",
		implemented=(
			"The double-holiday amount above a single ordinary day is booked on HOL_DBL. "
			"A worked double regular holiday's extra is two daily rates. An unworked one adds one daily rate on top of the single holiday."
		),
		other="Split the double regular holiday between PREM_RH and HOL_DBL.",
	),
	Reading(
		id="SIL_ANNIVERSARY_GRANT",
		implemented=(
			"Service incentive leave accrues as a five-day grant after 365 days of service. "
			"Proportionate accrual, months in the year divided by 12 times five, runs only when sil_accrual is Proportionate."
		),
		other="Accrue the five days in monthly installments from the first day of service.",
	),
)


READING_IDS = frozenset(item.id for item in READINGS)


def reading_ids(*ids: str) -> tuple[str, ...]:
	unknown = [item for item in ids if item not in READING_IDS]
	if unknown:
		raise KeyError(unknown)
	return ids
