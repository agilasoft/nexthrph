"""Write calculator results onto a payroll slip.

Payroll submit calls the calculators already in the package. An officer does
not retype them. DOLE premiums come from the attendance days on the slip.
SSS, PhilHealth, and Pag-IBIG shares are the full month on the second cutoff,
on a monthly slip, or on final pay. 13th-month pay is written only when that
run includes it. December annualization replaces this draft's withholding on
the closing slip of the year and on final pay. Final pay also writes
separation or retirement when the separation ground is set. A blank ground
does not invent an amount.

Wage-order amounts, the daily withholding grid, Form 2316 coordinates, and
the RMC No. 61-2024 alphalist widths are not read and not filled. A blank
company rate still raises. Blank is not zero.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from nexthrph.contributions import pagibig_premium, philhealth_premium
from nexthrph.employer_choices import PHILHEALTH_FULL_MONTH, PRIOR_TAXABLE, STATUTORY_SECOND_CUTOFF
from nexthrph.money import ZERO, centavo, money
from nexthrph.premium import DayFact, price_dole_premium_matrix
from nexthrph.separation import retirement_pay, separation_pay
from nexthrph.slip_controls import apply_slip_controls
from nexthrph.sss_lookup import SSSRow, classify_cutoff, compensation_for_msc, sss_shares_for_cutoff
from nexthrph.tax import Bracket, december_annualization
from nexthrph.thirteenth import EarningLine, SlipSlice, thirteenth_month_pay

# Article 82 classes. The premium matrix returns no components for these.
_EXEMPT = frozenset({"Managerial", "Managerial staff", "Field personnel", "Other exempt"})

EARNING_COMPONENTS = {
	"OT_ORD": "Ordinary Overtime",
	"OT_RD": "Rest Day or Special Day Overtime",
	"OT_RH": "Regular Holiday Overtime",
	"ND": "Night Differential",
	"PREM_RD": "Rest Day Premium",
	"PREM_SND": "Special Non-Working Premium",
	"PREM_SND_RD": "Special Non-Working and Rest Day Premium",
	"PREM_RH": "Regular Holiday Premium",
	"HOL_UNW": "Unworked Regular Holiday",
	"HOL_DBL": "Double Holiday Adjustment",
	"TH13": "13th Month within Basket",
	"TH13_TX": "13th Month and Other Benefits Excess",
}
EXIT_COMPONENTS = {
	"SEP_PAY": "Separation Pay Excluded",
	"SEP_TX": "Separation or Gratuity Taxable",
	"RET_PAY": "Retirement Pay",
}
DEDUCTION_COMPONENTS = {
	"SSS_EE": "SSS Employee Share",
	"SSS_MPF_EE": "SSS MPF Employee",
	"PHIC_EE": "PhilHealth Employee Share",
	"HDMF_EE": "Pag-IBIG Employee Share",
	"WHT": "Withholding Tax on Compensation",
}
EMPLOYER_COMPONENTS = {
	"SSS_ER": "SSS Employer Share",
	"SSS_EC": "SSS Employees Compensation",
	"SSS_MPF_ER": "SSS MPF Employer",
	"PHIC_ER": "PhilHealth Employer Share",
	"HDMF_ER": "Pag-IBIG Employer Share",
}
TAXABLE_EARNINGS = frozenset(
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
		"TH13_TX",
		"SEP_TX",
	}
)
PREMIUM_ABBRS = frozenset(name for name in EARNING_COMPONENTS if name not in ("TH13", "TH13_TX"))
STATUTORY_EE = frozenset({"SSS_EE", "SSS_MPF_EE", "PHIC_EE", "HDMF_EE"})
STATUTORY_ER = frozenset(EMPLOYER_COMPONENTS)
THIRTEENTH_ABBRS = frozenset({"TH13", "TH13_TX"})
EXIT_ABBRS = frozenset(EXIT_COMPONENTS)
_CHILD = {
	"earning": "earnings",
	"deduction": "deductions",
	"employer": "employer_contributions",
}


@dataclass(frozen=True)
class AttendanceDay:
	"""One calendar day the payroll can see.

	``hours_known`` is false when the row says the employee was present but does
	not say how many hours. The first eight hours of a worked holiday are still
	priced. Overtime already on the slip is left in place until every day in the
	period has known hours.
	"""

	work_date: date
	kind: str | None = None
	holiday_class: str | None = None
	holiday_classes: tuple[str, ...] = ()
	weekly_off: bool = False
	worked: bool = False
	paid_leave: bool = False
	hours_worked: object | None = None
	night_ordinary_hours: object = 0
	night_overtime_hours: object = 0
	worked_intervals: tuple[tuple[datetime, datetime], ...] | None = None
	meal_intervals: tuple[tuple[datetime, datetime], ...] | None = None
	hours_known: bool = False


@dataclass(frozen=True)
class PriorSlip:
	start: date
	end: date
	earnings: tuple[EarningLine, ...] = ()
	deductions: tuple[EarningLine, ...] = ()


@dataclass
class SlipDraft:
	employee: str
	start: date
	end: date
	pay_basis: str | None = None
	labor_standards_class: str | None = None
	is_mwe: bool = False
	rank_for_13th: str | None = None
	monthly_basic: object | None = None
	daily_rate: object | None = None
	earnings: list = field(default_factory=list)
	deductions: list = field(default_factory=list)
	employer_contributions: list = field(default_factory=list)
	attendance: list[AttendanceDay] = field(default_factory=list)
	prior_slips: list[PriorSlip] = field(default_factory=list)
	final_pay: bool = False
	separation_ground: str | None = None
	date_of_birth: date | None = None
	service_start: date | None = None
	service_end: date | None = None
	previous_employer_compensation: object = 0
	previous_employer_gross: object | None = None
	previous_employer_tax_withheld: object = 0
	other_benefits_in_basket: object = 0
	additional_installments: object = 0
	stated_monthly_basic: object | None = None
	gross_pay: object | None = None
	ph_calculator_note: str = ""


@dataclass
class PayrollPolicy:
	sss_rows: list[SSSRow]
	brackets: list[Bracket]
	phic_premium_rate: object = None
	phic_income_floor: object = None
	phic_income_ceiling: object = None
	phic_equal_sharing: bool = True
	phic_employee_share_percent: object = None
	partial_month: str = PHILHEALTH_FULL_MONTH
	hdmf_ee_rate_low: object = None
	hdmf_ee_rate_high: object = None
	hdmf_er_rate: object = None
	hdmf_fund_salary_threshold: object = None
	hdmf_max_fund_salary: object = None
	basket_amount: object = None
	eemr_factor: int = 365
	holiday_pay_covered: bool = True
	nd_covered: bool = True
	sss_compensation_includes_ot: bool = False
	statutory_cutoff: str = STATUTORY_SECOND_CUTOFF
	thirteenth_includes_cola: bool = False
	thirteenth_for_managerial: bool = False
	prior_employer_amount_basis: str = PRIOR_TAXABLE
	ordinary_hours: object | None = 8
	compressed_workweek: bool = False


class DetailRow:
	def __init__(self, abbr: str, amount: Decimal, tax_applicable: bool, salary_component: str) -> None:
		self.abbr = abbr
		self.abbreviation = abbr
		self.amount = amount
		self.is_tax_applicable = 1 if tax_applicable else 0
		self.salary_component = salary_component
		self.depends_on_payment_days = 0
		self.do_not_include_in_total = 0
		self.statistical_component = 0


def component_name(abbreviation: str) -> str:
	base, mwe = _split_mwe(abbreviation)
	catalog = {**EARNING_COMPONENTS, **EXIT_COMPONENTS, **DEDUCTION_COMPONENTS, **EMPLOYER_COMPONENTS}
	if base not in catalog:
		raise KeyError(abbreviation)
	name = catalog[base]
	return f"{name} (MWE)" if mwe else name


def component_side(abbreviation: str) -> str:
	base, _mwe = _split_mwe(abbreviation)
	if base in EMPLOYER_COMPONENTS:
		return "employer"
	if base in DEDUCTION_COMPONENTS:
		return "deduction"
	return "earning"


def component_tax_applicable(abbreviation: str) -> bool:
	base, mwe = _split_mwe(abbreviation)
	if mwe:
		return False
	return base in TAXABLE_EARNINGS


def compose_day_kind(
	*,
	holiday_class: str | None = None,
	holiday_classes: tuple[str, ...] = (),
	weekly_off: bool = False,
) -> str:
	"""Map holiday-list marks to a matrix day kind.

	A Regional row does not price a premium. Two different classes on one date
	have no matrix row, so the caller sets the kind.
	"""
	classes = list(holiday_classes)
	if holiday_class and holiday_class not in classes:
		classes.append(holiday_class)
	regular = sum(1 for item in classes if item == "Regular")
	special = sum(1 for item in classes if item == "Special Non-Working")
	if regular and special:
		raise ValueError(
			"This date is both a regular holiday and a special non-working day. "
			"Set the day kind. The premium matrix has no mixed double."
		)
	if regular >= 2 and weekly_off:
		return "double_regular_holiday_rest_day"
	if regular >= 2:
		return "double_regular_holiday"
	if special >= 2 and weekly_off:
		return "double_special_non_working_rest_day"
	if special >= 2:
		return "double_special_non_working"
	if regular and weekly_off:
		return "regular_holiday_rest_day"
	if regular:
		return "regular_holiday"
	if special and weekly_off:
		return "special_non_working_rest_day"
	if special:
		return "special_non_working"
	if weekly_off:
		return "rest_day"
	return "ordinary"


def intervals_from_punches(
	punches: list[tuple[datetime, str]],
) -> tuple[tuple[datetime, datetime], ...]:
	"""Pair IN with the next OUT. An open IN is not closed with a guessed time."""
	intervals: list[tuple[datetime, datetime]] = []
	pending: datetime | None = None
	for moment, log_type in sorted(punches, key=lambda item: item[0]):
		kind = str(log_type).strip().upper()
		if kind == "IN":
			pending = moment
		elif kind == "OUT":
			if pending is not None and moment > pending:
				intervals.append((pending, moment))
			pending = None
		else:
			raise ValueError("A checkin log type must be IN or OUT.")
	return tuple(intervals)


def meal_interval(work_date: date, unpaid_meal: str | None) -> tuple[datetime, datetime] | None:
	"""Parse a shift meal ``HH:MM-HH:MM``. An unreadable value is not a guessed hour."""
	if unpaid_meal is None or not str(unpaid_meal).strip() or "-" not in str(unpaid_meal):
		return None
	start_text, end_text = str(unpaid_meal).strip().split("-", 1)
	start_clock = _clock(start_text)
	end_clock = _clock(end_text)
	if start_clock is None or end_clock is None or end_clock <= start_clock:
		return None
	return (
		datetime.combine(work_date, start_clock),
		datetime.combine(work_date, end_clock),
	)


def closes_calendar_year(end: date) -> bool:
	"""True on the last day of December, the closing cutoff of the calendar year."""
	return end.month == 12 and end.day == calendar.monthrange(end.year, 12)[1]


def apply_payroll_submit(
	slips: list[SlipDraft],
	policy: PayrollPolicy,
	*,
	includes_thirteenth: bool,
) -> None:
	"""Apply the calculators to each slip in the run."""
	for slip in slips:
		apply_slip(slip, policy, includes_thirteenth=includes_thirteenth)


def apply_slip(
	slip: SlipDraft,
	policy: PayrollPolicy,
	*,
	includes_thirteenth: bool,
) -> str:
	"""Price one slip and replace the calculator-owned rows."""
	notes: list[str] = []
	owned: set[str] = set()
	amounts: dict[str, Decimal] = {}
	in_period = []
	seen_dates: set[date] = set()
	for day in sorted(slip.attendance, key=lambda item: item.work_date):
		if day.work_date in seen_dates or not (slip.start <= day.work_date <= slip.end):
			continue
		seen_dates.add(day.work_date)
		in_period.append(day)
	premium_lines = _premiums(slip, policy, in_period, owned, amounts, notes)
	earnings = _virtual_earnings(slip, owned, premium_lines)
	_statutory(slip, policy, earnings, owned, amounts, notes)
	if includes_thirteenth:
		_thirteenth(slip, policy, earnings, owned, amounts, notes)
		extras = [*premium_lines, *_thirteenth_lines(amounts)]
	else:
		extras = list(premium_lines)
	extras.extend(_exit_pay(slip, policy, owned, amounts, notes))
	earnings = _virtual_earnings(slip, owned, extras)
	withholding_replaced = closes_calendar_year(slip.end) or slip.final_pay
	if withholding_replaced:
		_annualize(slip, policy, earnings, amounts, owned, notes)
	_write(slip, owned, amounts)
	gross = sum((_amount(row) for row in _rows(slip, "earnings")), ZERO)
	_assign(slip, "gross_pay", centavo(gross))
	if hasattr(slip, "base_gross_pay"):
		_assign(slip, "base_gross_pay", centavo(gross))
	message = apply_slip_controls(slip)
	if message:
		raise ValueError(message)
	note = "\n".join(dict.fromkeys(item for item in notes if item))
	_assign(slip, "ph_calculator_note", note)
	_assign(slip, "withholding_replaced", withholding_replaced)
	return note


def _premiums(
	slip: SlipDraft,
	policy: PayrollPolicy,
	in_period: list[AttendanceDay],
	owned: set[str],
	amounts: dict[str, Decimal],
	notes: list[str],
) -> list[EarningLine]:
	if not in_period:
		return []
	if policy.compressed_workweek and policy.ordinary_hours is None:
		raise ValueError(
			"Compressed workweek is on, and the ordinary day length is not stored. "
			"Premiums are not priced from an assumed eight-hour day."
		)
	if not slip.labor_standards_class:
		raise ValueError(
			"Labor standards class is blank. Premiums are not priced until Article 82 is filled in."
		)
	if not slip.pay_basis:
		raise ValueError(
			"Pay basis is blank. Premiums are not priced until it is Monthly-paid or Daily-paid."
		)
	ordinary = money(8 if policy.ordinary_hours is None else policy.ordinary_hours)
	if slip.labor_standards_class in _EXEMPT:
		probe = price_dole_premium_matrix(
			pay_basis=slip.pay_basis,
			day_kind="ordinary",
			monthly_basic=slip.monthly_basic,
			daily_rate=slip.daily_rate,
			eemr_factor=policy.eemr_factor,
			hours_worked=0,
			labor_standards_class=slip.labor_standards_class,
			holiday_pay_covered=policy.holiday_pay_covered,
			nd_covered=policy.nd_covered,
			is_mwe=slip.is_mwe,
		)
		owned.update(_with_twins(PREMIUM_ABBRS))
		notes.append(probe.note)
		return []

	ordered = sorted(slip.attendance, key=lambda day: day.work_date)
	facts: list[DayFact] = []
	totals: dict[str, Decimal] = {}
	seen: set[date] = set()
	for day in ordered:
		if day.work_date in seen:
			continue
		seen.add(day.work_date)
		kind = day.kind or compose_day_kind(
			holiday_class=day.holiday_class,
			holiday_classes=day.holiday_classes,
			weekly_off=day.weekly_off,
		)
		facts.append(
			DayFact(kind, worked=_marked_worked(day), paid_leave=day.paid_leave)
		)
		if not (slip.start <= day.work_date <= slip.end):
			continue
		priced = price_dole_premium_matrix(
			pay_basis=slip.pay_basis,
			day_kind=kind,
			monthly_basic=slip.monthly_basic,
			daily_rate=slip.daily_rate,
			eemr_factor=policy.eemr_factor,
			hours_worked=_hours_argument(day, ordinary),
			night_ordinary_hours=day.night_ordinary_hours,
			night_overtime_hours=day.night_overtime_hours,
			worked_intervals=list(day.worked_intervals) if day.worked_intervals is not None else None,
			meal_intervals=list(day.meal_intervals) if day.meal_intervals is not None else None,
			ordinary_hours=ordinary,
			labor_standards_class=slip.labor_standards_class,
			holiday_pay_covered=policy.holiday_pay_covered,
			nd_covered=policy.nd_covered,
			is_mwe=slip.is_mwe,
			attendance=list(facts),
		)
		for abbr, amount in priced.components.items():
			totals[abbr] = totals.get(abbr, ZERO) + amount
		if priced.note:
			notes.append(priced.note)
	if _period_hours_complete(slip, in_period):
		owned.update(_with_twins(PREMIUM_ABBRS))
	else:
		owned.update(_with_twins(set(totals)))
		notes.append(
			"Some attendance days have no hours, so overtime already on the slip was left in place."
		)
	for abbr, amount in totals.items():
		rounded = centavo(amount)
		if rounded != 0:
			amounts[abbr] = rounded
	return [
		EarningLine(abbr, amounts[abbr], tax_applicable=component_tax_applicable(abbr))
		for abbr in totals
		if abbr in amounts
	]


def _statutory(
	slip: SlipDraft,
	policy: PayrollPolicy,
	earnings: list[EarningLine],
	owned: set[str],
	amounts: dict[str, Decimal],
	notes: list[str],
) -> None:
	month_lines = list(earnings)
	for prior in _same_month(slip):
		month_lines.extend(prior.earnings)
	earned_basic = compensation_for_msc(month_lines, include_overtime=False)
	cutoff = classify_cutoff(slip.start, slip.end)
	use_assignment = slip.monthly_basic is not None and not _same_month(slip) and (
		cutoff == "second" or (slip.final_pay and cutoff == "first")
	)
	sss_basic = money(slip.monthly_basic) if use_assignment else earned_basic
	overtime = ZERO
	if policy.sss_compensation_includes_ot:
		overtime = compensation_for_msc(month_lines, include_overtime=True) - earned_basic
	sss = sss_shares_for_cutoff(
		sss_basic + overtime,
		policy.sss_rows,
		period_start=slip.start,
		period_end=slip.end,
		include_overtime=policy.sss_compensation_includes_ot,
		final_pay=slip.final_pay,
		timing=policy.statutory_cutoff,
	)
	philhealth_basic = money(slip.monthly_basic) if slip.monthly_basic is not None else earned_basic
	philhealth = philhealth_premium(
		monthly_basic=philhealth_basic,
		premium_rate=policy.phic_premium_rate,
		income_floor=policy.phic_income_floor,
		income_ceiling=policy.phic_income_ceiling,
		equal_sharing=policy.phic_equal_sharing,
		employee_share_percent=policy.phic_employee_share_percent,
		partial_month=policy.partial_month,
		stated_monthly_basic=slip.stated_monthly_basic,
	).on_cutoff(
		period_start=slip.start,
		period_end=slip.end,
		final_pay=slip.final_pay,
		timing=policy.statutory_cutoff,
	)
	pagibig = pagibig_premium(
		fund_salary=philhealth_basic,
		employee_rate_low=policy.hdmf_ee_rate_low,
		employee_rate_high=policy.hdmf_ee_rate_high,
		employer_rate=policy.hdmf_er_rate,
		fund_salary_threshold=policy.hdmf_fund_salary_threshold,
		maximum_fund_salary=policy.hdmf_max_fund_salary,
	).on_cutoff(
		period_start=slip.start,
		period_end=slip.end,
		final_pay=slip.final_pay,
		timing=policy.statutory_cutoff,
	)
	owned.update(STATUTORY_EE)
	owned.update(STATUTORY_ER)
	for abbr, amount in sss.components.items():
		if amount != 0:
			amounts[abbr] = centavo(amount)
	if philhealth.employee_share != 0:
		amounts["PHIC_EE"] = philhealth.employee_share
	if philhealth.employer_share != 0:
		amounts["PHIC_ER"] = philhealth.employer_share
	if pagibig.employee_share != 0:
		amounts["HDMF_EE"] = pagibig.employee_share
	if pagibig.employer_share != 0:
		amounts["HDMF_ER"] = pagibig.employer_share
	if cutoff == "first" and not slip.final_pay:
		notes.append(
			"The first bimonthly cutoff does not deduct SSS, PhilHealth, or Pag-IBIG. "
			"The full month is booked on the second cutoff."
		)


def _thirteenth(
	slip: SlipDraft,
	policy: PayrollPolicy,
	earnings: list[EarningLine],
	owned: set[str],
	amounts: dict[str, Decimal],
	notes: list[str],
) -> None:
	if not slip.rank_for_13th:
		raise ValueError(
			"Rank for 13th month is blank. Fill it before this run pays 13th-month pay."
		)
	year = slip.end.year
	slices: list[SlipSlice] = []
	for prior in slip.prior_slips:
		if prior.start.year != year or prior.end.year != year:
			continue
		slices.append(SlipSlice(prior.start, prior.end, True, prior.earnings))
	slices.append(SlipSlice(slip.start, slip.end, True, _without_thirteenth(earnings)))
	integrated: frozenset[str] = frozenset()
	if policy.thirteenth_includes_cola:
		integrated = frozenset({"COLA", "COLA_MWE"})
	result = thirteenth_month_pay(
		slices,
		rank_for_13th=slip.rank_for_13th,
		year=year,
		basket_amount=policy.basket_amount,
		other_benefits_in_basket=slip.other_benefits_in_basket,
		integrated_components=integrated,
		managerial_policy_grant=policy.thirteenth_for_managerial,
		additional_installments=slip.additional_installments,
		service_start=slip.service_start,
		service_end=slip.service_end,
	)
	notes.append(result.note)
	if result.th13 is None or result.th13_tx is None:
		return
	owned.update(THIRTEENTH_ABBRS)
	if result.th13 != 0:
		amounts["TH13"] = result.th13
	if result.th13_tx != 0:
		amounts["TH13_TX"] = result.th13_tx


def _exit_pay(
	slip: SlipDraft,
	policy: PayrollPolicy,
	owned: set[str],
	amounts: dict[str, Decimal],
	notes: list[str],
) -> list[EarningLine]:
	"""Statutory separation or retirement on final pay. A blank ground writes nothing."""
	if not slip.final_pay:
		return []
	ground = (slip.separation_ground or "").strip()
	if not ground:
		notes.append(
			"Separation ground is blank. Final pay did not compute separation or retirement."
		)
		return []
	if slip.service_start is None:
		raise ValueError(
			"Date of joining is blank. Final pay cannot compute separation or retirement."
		)
	if slip.monthly_basic is None or slip.monthly_basic == "":
		raise ValueError(
			"Monthly basic is blank. Final pay cannot compute separation or retirement."
		)
	separation_date = slip.service_end or slip.end
	if ground == "Retirement":
		result = retirement_pay(
			date_of_joining=slip.service_start,
			retirement_date=separation_date,
			pay_basis=slip.pay_basis or "Monthly-paid",
			monthly_basic=slip.monthly_basic,
			daily_rate=slip.daily_rate,
			eemr_factor=policy.eemr_factor,
			date_of_birth=slip.date_of_birth,
		)
		notes.append(result.note)
		if result.component is None or result.amount == 0:
			return []
		owned.update(EXIT_ABBRS)
		amounts[result.component] = result.amount
		return [
			EarningLine(
				result.component,
				result.amount,
				tax_applicable=component_tax_applicable(result.component),
			)
		]
	result = separation_pay(
		ground=ground,
		date_of_joining=slip.service_start,
		separation_date=separation_date,
		monthly_basic=slip.monthly_basic,
	)
	notes.append(result.note)
	if ground == "Closure or cessation":
		notes.append(
			"Serious-losses closure was not flagged, so this was not treated as that case."
		)
	if result.component is None or result.amount == 0:
		return []
	owned.update(EXIT_ABBRS)
	amounts[result.component] = result.amount
	return [
		EarningLine(
			result.component,
			result.amount,
			tax_applicable=component_tax_applicable(result.component),
		)
	]


def _annualize(
	slip: SlipDraft,
	policy: PayrollPolicy,
	earnings: list[EarningLine],
	amounts: dict[str, Decimal],
	owned: set[str],
	notes: list[str],
) -> None:
	year = slip.end.year
	taxable = sum(
		(money(line.amount) for line in earnings if line.tax_applicable),
		ZERO,
	)
	statutory = sum(
		(amounts.get(abbr, ZERO) for abbr in STATUTORY_EE),
		ZERO,
	)
	withheld = ZERO
	for prior in slip.prior_slips:
		if prior.start.year != year or prior.end.year != year:
			continue
		for line in prior.earnings:
			if line.tax_applicable and line.abbreviation not in THIRTEENTH_ABBRS:
				taxable += money(line.amount)
			elif line.abbreviation == "TH13_TX":
				taxable += money(line.amount)
		for line in prior.deductions:
			if line.abbreviation in STATUTORY_EE:
				statutory += money(line.amount)
			elif line.abbreviation == "WHT":
				withheld += money(line.amount)
	current_wht = _current_wht(slip)
	result = december_annualization(
		taxable_earnings=taxable,
		employee_statutory=statutory,
		brackets=policy.brackets,
		previous_employer_compensation=_or_zero(slip.previous_employer_compensation),
		previous_employer_gross=_or_zero(slip.previous_employer_gross)
		if policy.prior_employer_amount_basis != PRIOR_TAXABLE
		else slip.previous_employer_gross,
		prior_employer_amount_basis=policy.prior_employer_amount_basis,
		previous_employer_tax_withheld=_or_zero(slip.previous_employer_tax_withheld),
		tax_withheld_on_submitted_slips=withheld,
	)
	owned.add("WHT")
	amounts["WHT"] = centavo(current_wht + result.withholding_delta(current_wht))
	notes.append(result.note)


def _virtual_earnings(
	slip: SlipDraft,
	owned: set[str],
	extra: list[EarningLine],
) -> list[EarningLine]:
	"""Earnings after calculator-owned rows are replaced and before they are written."""
	kept = [
		EarningLine(_abbr(row), _amount(row), tax_applicable=_tax_flag(row))
		for row in _rows(slip, "earnings")
		if _abbr(row) not in owned
	]
	kept.extend(extra)
	return kept


def _thirteenth_lines(amounts: dict[str, Decimal]) -> list[EarningLine]:
	lines = []
	for abbr in ("TH13", "TH13_TX"):
		if abbr in amounts and amounts[abbr] != 0:
			lines.append(
				EarningLine(abbr, amounts[abbr], tax_applicable=component_tax_applicable(abbr))
			)
	return lines


def _without_thirteenth(lines: list[EarningLine]) -> list[EarningLine]:
	return [line for line in lines if line.abbreviation not in THIRTEENTH_ABBRS]


def _same_month(slip: SlipDraft) -> list[PriorSlip]:
	return [
		prior
		for prior in slip.prior_slips
		if prior.start.year == slip.start.year
		and prior.start.month == slip.start.month
		and prior.end.year == slip.end.year
		and prior.end.month == slip.end.month
	]


def _current_wht(slip: SlipDraft) -> Decimal:
	total = ZERO
	for row in _rows(slip, "deductions"):
		if _abbr(row) == "WHT":
			total += _amount(row)
	return total


def _write(slip: object, owned: set[str], amounts: dict[str, Decimal]) -> None:
	if _is_frappe_slip(slip):
		_write_frappe(slip, owned, amounts)
		return
	_write_plain(slip, owned, amounts)


def _write_plain(slip: object, owned: set[str], amounts: dict[str, Decimal]) -> None:
	for fieldname in _CHILD.values():
		rows = _rows(slip, fieldname)
		kept = [row for row in rows if _abbr(row) not in owned]
		rows[:] = kept
	for abbr, amount in amounts.items():
		if amount == 0:
			continue
		fieldname = _CHILD[component_side(abbr)]
		rows = _rows(slip, fieldname)
		rows.append(
			_make_row(rows, abbr, amount)
		)


def _write_frappe(slip: object, owned: set[str], amounts: dict[str, Decimal]) -> None:
	for fieldname in _CHILD.values():
		try:
			current = list(slip.get(fieldname) or [])
		except (AttributeError, KeyError) as exc:
			raise ValueError(
				f"Salary Slip has no {fieldname} table, so calculator lines for that table were not written."
			) from exc
		for row in current:
			if _abbr(row) in owned:
				slip.remove(row)
	for abbr, amount in amounts.items():
		if amount == 0:
			continue
		fieldname = _CHILD[component_side(abbr)]
		slip.append(
			fieldname,
			{
				"salary_component": component_name(abbr),
				"abbr": abbr,
				"amount": amount,
				"is_tax_applicable": 1 if component_tax_applicable(abbr) else 0,
				"depends_on_payment_days": 0,
			},
		)


def _make_row(rows: list, abbr: str, amount: Decimal) -> object:
	tax = component_tax_applicable(abbr)
	name = component_name(abbr)
	if rows and isinstance(rows[0], dict):
		return {
			"abbr": abbr,
			"abbreviation": abbr,
			"amount": amount,
			"is_tax_applicable": 1 if tax else 0,
			"salary_component": name,
		}
	return DetailRow(abbr, amount, tax, name)


def _rows(slip: object, fieldname: str) -> list:
	rows = getattr(slip, fieldname, None)
	if rows is None:
		rows = []
		setattr(slip, fieldname, rows)
	return rows


def _is_frappe_slip(slip: object) -> bool:
	return getattr(slip, "doctype", None) == "Salary Slip" and callable(getattr(slip, "append", None))


def _period_hours_complete(slip: SlipDraft, in_period: list[AttendanceDay]) -> bool:
	"""True when every date in the slip has an hours-known attendance day."""
	by_date = {day.work_date: day for day in in_period}
	cursor = slip.start
	while cursor <= slip.end:
		day = by_date.get(cursor)
		if day is None or not day.hours_known:
			return False
		cursor += timedelta(days=1)
	return True


def _hours_argument(day: AttendanceDay, ordinary: Decimal) -> object:
	if day.worked_intervals is not None:
		return 0
	if day.hours_worked is not None:
		return day.hours_worked
	if day.worked:
		return ordinary
	return 0


def _marked_worked(day: AttendanceDay) -> bool:
	if day.worked_intervals:
		return True
	if day.hours_worked is not None:
		return money(day.hours_worked) > 0
	return day.worked


def _with_twins(abbreviations: set[str] | frozenset[str]) -> set[str]:
	owned = set()
	for abbr in abbreviations:
		owned.add(abbr)
		if abbr.endswith("_MWE"):
			owned.add(abbr[: -len("_MWE")])
		else:
			owned.add(f"{abbr}_MWE")
	return owned


def _split_mwe(abbreviation: str) -> tuple[str, bool]:
	if abbreviation.endswith("_MWE"):
		return abbreviation[: -len("_MWE")], True
	return abbreviation, False


def _abbr(row: object) -> str:
	if isinstance(row, dict):
		abbr = row.get("abbr") or row.get("abbreviation")
	else:
		abbr = getattr(row, "abbr", None) or getattr(row, "abbreviation", None)
	if not abbr:
		raise ValueError("A salary detail row needs an abbreviation.")
	return str(abbr)


def _amount(row: object) -> Decimal:
	if isinstance(row, dict):
		value = row.get("amount") or 0
	else:
		value = getattr(row, "amount", 0) or 0
	return money(value)


def _tax_flag(row: object) -> bool:
	if isinstance(row, dict):
		return bool(row.get("is_tax_applicable") or row.get("tax_applicable"))
	return bool(getattr(row, "is_tax_applicable", 0) or getattr(row, "tax_applicable", 0))


def _or_zero(value: object) -> object:
	if value is None or value == "":
		return 0
	return value


def _assign(slip: object, fieldname: str, value: object) -> None:
	try:
		setattr(slip, fieldname, value)
	except (AttributeError, TypeError):
		return


def _clock(value: str) -> time | None:
	text = value.strip()
	parts = text.split(":")
	if len(parts) != 2:
		return None
	try:
		hour = int(parts[0])
		minute = int(parts[1])
	except ValueError:
		return None
	if hour > 23 or minute > 59:
		return None
	return time(hour, minute)
