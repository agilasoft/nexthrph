"""Statutory advisory check rules.

The payroll officer opens each official page and records No change or Change.
This module does not fetch those pages and does not invent a peso figure.
Auto Repeat opens the monthly run on the 20th and the Monday year-turn run.
The pure functions are what a site calls; they do not need Frappe.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Mapping, Sequence

from nexthrph.official_tables import (
	BASKET_REF,
	BIR_WHT_REF,
	DE_MINIMIS_REF,
	PAGIBIG_CIRCULAR_REF,
	PHILHEALTH_ADVISORY_REF,
	SSS_CIRCULAR_REF,
)

DRAFT = "Draft"
IN_REVIEW = "In review"
STATUS_NO_CHANGE = "No change"
CHANGE_PENDING = "Change pending"
APPLIED = "Applied"
APPROVED_STATUSES = frozenset({STATUS_NO_CHANGE, APPLIED})
OPEN_STATUSES = frozenset({DRAFT, IN_REVIEW, CHANGE_PENDING})

NOT_OPENED = "Not opened"
RESULT_NO_CHANGE = "No change"
RESULT_CHANGE = "Change"
DONE_RESULTS = frozenset({RESULT_NO_CHANGE, RESULT_CHANGE})

MONTHLY = "Monthly"
YEAR_TURN = "Year-turn"
OUT_OF_CYCLE = "Out of cycle"
RUN_TYPES = (MONTHLY, YEAR_TURN, OUT_OF_CYCLE)

MONTH_NAMES = (
	"January",
	"February",
	"March",
	"April",
	"May",
	"June",
	"July",
	"August",
	"September",
	"October",
	"November",
	"December",
)


@dataclass(frozen=True)
class SourceSpec:
	source: str
	url: str
	tables: str
	baseline_issuance: str


SOURCES: tuple[SourceSpec, ...] = (
	SourceSpec(
		"Official Gazette",
		"https://www.officialgazette.gov.ph/",
		"T1, T3",
		"",
	),
	SourceSpec(
		"NWPC wage orders",
		"https://nwpc.dole.gov.ph/",
		"T2, T9",
		"",
	),
	SourceSpec(
		"DOLE labor advisories",
		"https://www.dole.gov.ph/",
		"Holiday pay, 13th month, final pay, leave",
		"",
	),
	SourceSpec(
		"SSS",
		"https://www.sss.gov.ph/sss-contribution-table/",
		"T4, T11",
		SSS_CIRCULAR_REF,
	),
	SourceSpec(
		"PhilHealth",
		"https://www.philhealth.gov.ph/advisories/",
		"T5, T11",
		PHILHEALTH_ADVISORY_REF,
	),
	SourceSpec(
		"Pag-IBIG",
		"https://www.pagibigfund.gov.ph/",
		"T6, T11",
		PAGIBIG_CIRCULAR_REF,
	),
	SourceSpec(
		"BIR",
		"https://www.bir.gov.ph/",
		"T7, T8, T9, T10, T11",
		f"{BIR_WHT_REF}; {BASKET_REF}; {DE_MINIMIS_REF}",
	),
	SourceSpec(
		"Agency due-date notices",
		"My.SSS; PhilHealth EPRS; Virtual Pag-IBIG; BIR eFPS or eBIRForms",
		"T11",
		"",
	),
)

_BY_SOURCE = {spec.source: spec for spec in SOURCES}


@dataclass(frozen=True)
class SourceRow:
	source: str
	url: str = ""
	tables: str = ""
	previous_issuance: str = ""
	issuance_seen: str = ""
	result: str = NOT_OPENED
	effectivity: date | None = None
	attachment: str = ""
	objects_updated: str = ""


@dataclass(frozen=True)
class AdvisoryRun:
	run_type: str
	status: str = DRAFT
	payroll_month: date | None = None
	opened_on: date | None = None
	company: str = ""
	prepared_by: str = ""
	approved_by: str = ""
	first_open_period: date | None = None
	is_template: bool = False
	sources: tuple[SourceRow, ...] = ()


@dataclass(frozen=True)
class LinkedCheck:
	name: str
	company: str
	run_type: str
	payroll_month: date
	status: str
	is_template: bool = False
	cancelled: bool = False


@dataclass(frozen=True)
class YearTurnCheck:
	name: str
	status: str
	payroll_month: date
	cancelled: bool = False


@dataclass(frozen=True)
class OpenEffectivity:
	name: str
	status: str
	effectivity: date


@dataclass(frozen=True)
class OpenedRun:
	name: str
	auto_repeat: str = ""
	company: str = ""
	payroll_month: date | None = None


@dataclass(frozen=True)
class RepeatPlan:
	run_type: str
	frequency: str
	start_date: date
	next_schedule_date: date
	submit_on_creation: bool = False
	repeat_on_day: int | None = None
	repeat_on_weekday: str | None = None
	end_date: date | None = None


def as_date(value: date | str | None) -> date | None:
	if value is None or value == "":
		return None
	if isinstance(value, date):
		return value
	return date.fromisoformat(str(value)[:10])


def month_start(day: date) -> date:
	return date(day.year, day.month, 1)


def shift_month(day: date, months: int) -> date:
	index = day.month - 1 + months
	return date(day.year + index // 12, index % 12 + 1, 1)


def month_label(day: date) -> str:
	return f"{MONTH_NAMES[day.month - 1]} {day.year}"


def same_month(left: date, right: date) -> bool:
	return left.year == right.year and left.month == right.month


def payroll_month_for(run_type: str, opened_on: date) -> date:
	"""Month whose payroll this opening clears.

	A Monthly run opened on or after the 20th clears the next month. A
	catch-up before the 20th clears the month it is opened in, which is the
	month the missed 20th already targeted. Year-turn and out-of-cycle runs
	clear the month they are opened in until an effectivity says otherwise.
	"""
	if run_type == MONTHLY and opened_on.day >= 20:
		return shift_month(opened_on, 1)
	return month_start(opened_on)


def baseline_previous() -> dict[str, str]:
	return {spec.source: spec.baseline_issuance for spec in SOURCES}


def previous_from_approved(rows: Sequence[SourceRow]) -> dict[str, str]:
	"""Issuance the next run must show as previous_issuance."""
	by_source = {row.source: row for row in rows}
	copied: dict[str, str] = {}
	for spec in SOURCES:
		row = by_source.get(spec.source)
		if row and row.issuance_seen.strip():
			copied[spec.source] = row.issuance_seen.strip()
		elif row and row.previous_issuance.strip():
			copied[spec.source] = row.previous_issuance.strip()
		else:
			copied[spec.source] = spec.baseline_issuance
	return copied


def seed_sources(previous: Mapping[str, str] | None = None) -> tuple[SourceRow, ...]:
	chosen = previous or baseline_previous()
	return tuple(
		SourceRow(
			source=spec.source,
			url=spec.url,
			tables=spec.tables,
			previous_issuance=chosen.get(spec.source, spec.baseline_issuance),
			result=NOT_OPENED,
		)
		for spec in SOURCES
	)


def template_run(run_type: str) -> AdvisoryRun:
	if run_type not in (MONTHLY, YEAR_TURN):
		raise ValueError(f"{run_type} is not an Auto Repeat template")
	return AdvisoryRun(
		run_type=run_type,
		status=DRAFT,
		is_template=True,
		sources=seed_sources(),
	)


def _monday_on_or_after(day: date) -> date:
	return day + timedelta(days=(0 - day.weekday()) % 7)


def _in_year_turn_window(day: date) -> bool:
	return day.month in (12, 1)


def next_monthly_open(on_or_after: date) -> date:
	if on_or_after.day <= 20:
		return date(on_or_after.year, on_or_after.month, 20)
	return shift_month(on_or_after, 1).replace(day=20)


def next_year_turn_open(on_or_after: date) -> date:
	monday = _monday_on_or_after(on_or_after)
	if _in_year_turn_window(monday):
		return monday
	december = date(on_or_after.year, 12, 1)
	return _monday_on_or_after(december)


def year_turn_window(day: date) -> tuple[date, date]:
	if day.month == 12:
		return date(day.year, 12, 1), date(day.year + 1, 1, 31)
	if day.month == 1:
		return date(day.year - 1, 12, 1), date(day.year, 1, 31)
	raise ValueError(f"{day.isoformat()} is outside December and January")


def year_turn_plan_dates(today: date) -> tuple[date, date, date]:
	"""Start, end, and next Monday Frappe can store without an end-date error.

	31 January cannot be the end date on that same day. The plan then uses
	the next December.
	"""
	opening = next_year_turn_open(today)
	start, end = year_turn_window(opening)
	if end <= today:
		opening = next_year_turn_open(end + timedelta(days=1))
		start, end = year_turn_window(opening)
	return start, end, opening


def next_scheduled_open(run_type: str, on_or_after: date) -> date:
	if run_type == MONTHLY:
		return next_monthly_open(on_or_after)
	if run_type == YEAR_TURN:
		return next_year_turn_open(on_or_after)
	raise ValueError(f"{run_type} is not opened by Auto Repeat")


def is_scheduled_open(run_type: str, day: date) -> bool:
	if run_type == MONTHLY:
		return day.day == 20
	if run_type == YEAR_TURN:
		return day.weekday() == 0 and _in_year_turn_window(day)
	return False


def is_this_repeats_copy(auto_repeat: str | None, repeat_name: str) -> bool:
	"""True when this document is already the copy that Auto Repeat opened."""
	return bool(auto_repeat) and auto_repeat == repeat_name


def shared_copy_status(
	auto_repeat: str | None, company: str | None, repeat_name: str
) -> str:
	"""How a non-template run opened today relates to this Auto Repeat.

	``linked`` is already this repeat's copy. ``adopt`` is a company-less draft
	with no link, including one an earlier fallback inserted before the link
	was stored: claim it instead of opening a second shared run. ``manual`` is
	a company run, or another Auto Repeat, and does not stand in for this one.
	"""
	if is_this_repeats_copy(auto_repeat, repeat_name):
		return "linked"
	if (auto_repeat or "").strip() or (company or "").strip():
		return "manual"
	return "adopt"


def shared_open_decision(
	rows: Sequence[OpenedRun],
	*,
	run_type: str,
	opened_on: date,
	repeat_name: str,
) -> tuple[bool, str | None]:
	"""Whether today's shared copy exists, and which draft to claim.

	A document that already has this Auto Repeat's link counts, and no other
	draft is claimed. Otherwise, on a scheduled open day only, one company-less
	draft whose payroll month is the month this opening clears is claimed.
	A company run, a different month, and a catch-up on any other day are left
	alone. The insert sets the link before an officer can assign a company, so
	a run that already names a company is not this shared copy.
	"""
	expected = payroll_month_for(run_type, opened_on)
	adoptable: list[str] = []
	for row in rows:
		status = shared_copy_status(row.auto_repeat, row.company, repeat_name)
		if status == "linked":
			return True, None
		if status != "adopt" or row.payroll_month is None:
			continue
		if month_start(row.payroll_month) == expected:
			adoptable.append(row.name)
	if is_scheduled_open(run_type, opened_on) and adoptable:
		return True, adoptable[0]
	return False, None


def change_blocks_payroll(check_company: str | None, payroll_company: str) -> bool:
	"""A Change with no company is unassigned, so every company waits."""
	assigned = (check_company or "").strip()
	return not assigned or assigned == payroll_company


def pin_target(run_type: str, today: date, *, opened_today: bool) -> date:
	"""Next Auto Repeat date. After today's run exists, pin the following one."""
	if opened_today:
		return next_scheduled_open(run_type, today + timedelta(days=1))
	return next_scheduled_open(run_type, today)


def auto_repeat_plans(today: date) -> tuple[RepeatPlan, ...]:
	start, end, opening = year_turn_plan_dates(today)
	monthly_on = next_monthly_open(today)
	return (
		RepeatPlan(
			run_type=MONTHLY,
			frequency="Monthly",
			start_date=monthly_on,
			next_schedule_date=monthly_on,
			repeat_on_day=20,
			submit_on_creation=False,
		),
		RepeatPlan(
			run_type=YEAR_TURN,
			frequency="Weekly",
			start_date=start,
			end_date=end,
			next_schedule_date=opening,
			repeat_on_weekday="Monday",
			submit_on_creation=False,
		),
	)


def normalize_run(run: AdvisoryRun) -> AdvisoryRun:
	status = run.status or DRAFT
	payroll_month = as_date(run.payroll_month)
	if payroll_month is not None:
		payroll_month = month_start(payroll_month)
	sources = []
	for row in run.sources:
		spec = _BY_SOURCE.get(row.source)
		sources.append(
			replace(
				row,
				url=spec.url if spec else row.url.strip(),
				tables=spec.tables if spec else row.tables.strip(),
				previous_issuance=row.previous_issuance.strip(),
				issuance_seen=row.issuance_seen.strip(),
				result=row.result or NOT_OPENED,
				effectivity=as_date(row.effectivity),
				attachment=row.attachment.strip(),
				objects_updated=row.objects_updated.strip(),
			)
		)
	return replace(
		run,
		status=status,
		company=run.company.strip(),
		prepared_by=run.prepared_by.strip(),
		approved_by=run.approved_by.strip(),
		payroll_month=payroll_month,
		opened_on=as_date(run.opened_on),
		first_open_period=as_date(run.first_open_period),
		sources=tuple(sources),
	)


def with_previous(run: AdvisoryRun, expected: Mapping[str, str]) -> AdvisoryRun:
	rows = tuple(
		replace(row, previous_issuance=expected.get(row.source, "").strip())
		for row in run.sources
	)
	return replace(run, sources=rows)


def assign_actors(
	run: AdvisoryRun,
	session_user: str | None,
	*,
	claim_preparer: bool,
	claim_approver: bool,
) -> AdvisoryRun:
	if run.is_template or not session_user:
		return run
	prepared = run.prepared_by
	approved = run.approved_by
	if claim_preparer:
		prepared = session_user
	if claim_approver and not approved:
		approved = session_user
	return replace(run, prepared_by=prepared, approved_by=approved)


def validate_run(
	run: AdvisoryRun, expected_previous: Mapping[str, str] | None = None
) -> list[str]:
	errors: list[str] = []
	if run.run_type not in RUN_TYPES:
		errors.append("Run Type must be Monthly, Year-turn, or Out of cycle.")
		return errors
	if run.is_template:
		if run.status != DRAFT:
			errors.append("The Auto Repeat template stays Draft.")
		errors.extend(_source_set_errors(run))
		return errors

	if not run.opened_on:
		errors.append("Set the date the run was opened.")
	elif run.run_type == YEAR_TURN and not _in_year_turn_window(run.opened_on):
		errors.append("Year-turn runs open from 1 December through 31 January.")
	if not run.payroll_month:
		errors.append("Set the payroll month this run clears.")
	elif run.payroll_month.day != 1:
		errors.append("Payroll month is stored as the first day of that month.")
	has_change = any(
		row.result == RESULT_CHANGE and row.source in _BY_SOURCE for row in run.sources
	)
	if has_change and not run.company:
		errors.append(
			"Set the company before recording a Change. "
			"Until then, every company's payroll waits on this effectivity."
		)
	elif run.status != DRAFT and not run.company:
		errors.append("Set the company before sending the run for review.")
	if run.status not in OPEN_STATUSES | APPROVED_STATUSES:
		errors.append(f"Status {run.status} is not a statutory advisory status.")

	errors.extend(_source_set_errors(run))
	if expected_previous is not None:
		errors.extend(_previous_errors(run, expected_previous))
	errors.extend(_row_result_errors(run))
	errors.extend(_actor_errors(run))
	if run.run_type == OUT_OF_CYCLE and run.status != DRAFT:
		errors.extend(_out_of_cycle_month_errors(run))
	return errors


def _source_set_errors(run: AdvisoryRun) -> list[str]:
	names = [row.source for row in run.sources]
	expected = [spec.source for spec in SOURCES]
	missing = [source for source in expected if source not in names]
	unknown = [source for source in names if source not in _BY_SOURCE]
	duplicate = sorted({source for source in names if names.count(source) > 1})
	if not missing and not unknown and not duplicate:
		return []
	detail = []
	if missing:
		detail.append("missing " + ", ".join(missing))
	if unknown:
		detail.append("unknown " + ", ".join(unknown))
	if duplicate:
		detail.append("duplicate " + ", ".join(duplicate))
	return ["The run needs one row per official source: " + "; ".join(detail) + "."]


def _previous_errors(run: AdvisoryRun, expected: Mapping[str, str]) -> list[str]:
	errors = []
	for row in run.sources:
		if row.source not in _BY_SOURCE:
			continue
		wanted = expected.get(row.source, "").strip()
		if row.previous_issuance.strip() != wanted:
			errors.append(
				f"{row.source}: previous issuance is {row.previous_issuance!r} "
				f"and the last approved run has {wanted!r}. "
				"Fix the copy-forward before opening a new page."
			)
	return errors


def _row_result_errors(run: AdvisoryRun) -> list[str]:
	errors: list[str] = []
	changes = []
	for row in run.sources:
		if row.source not in _BY_SOURCE:
			continue
		if row.result not in {NOT_OPENED, RESULT_NO_CHANGE, RESULT_CHANGE}:
			errors.append(f"{row.source}: result must be Not opened, No change, or Change.")
			continue
		if run.status != DRAFT and row.result == NOT_OPENED:
			errors.append(f"{row.source} is still Not opened and cannot be approved.")
		if row.result in DONE_RESULTS:
			if not row.issuance_seen:
				errors.append(f"{row.source}: record the issuance number and date that is posted.")
			if not row.attachment:
				errors.append(f"{row.source}: attach the issuance PDF or the portal notice.")
		if row.result == RESULT_CHANGE:
			changes.append(row)
			if not row.effectivity:
				errors.append(
					f"{row.source}: set the effectivity date printed on the issuance."
				)
			if run.status != DRAFT and not row.objects_updated:
				errors.append(
					f"{row.source}: record the Company, Branch, schedule, or slab that was updated."
				)
	if run.status == STATUS_NO_CHANGE and any(
		row.result != RESULT_NO_CHANGE for row in run.sources if row.source in _BY_SOURCE
	):
		errors.append("No change requires every source row to be No change.")
	if run.status in {CHANGE_PENDING, APPLIED} and not changes:
		errors.append("Change pending and Applied need at least one Change row.")
	if run.status in {CHANGE_PENDING, APPLIED} and changes and not run.first_open_period:
		errors.append(
			"Set the first payroll period that may use the changed figure. "
			"A period that contains the effectivity date, or a later period."
		)
	return errors


def _actor_errors(run: AdvisoryRun) -> list[str]:
	if run.status == DRAFT:
		return []
	errors = []
	if not run.prepared_by:
		errors.append("The payroll officer who prepared the run is not set.")
	if run.status in APPROVED_STATUSES:
		if not run.approved_by:
			errors.append("The finance reviewer who approved the run is not set.")
		elif run.prepared_by and run.approved_by == run.prepared_by:
			errors.append(
				"The finance reviewer must be a different user from the payroll officer "
				"who prepared the run."
			)
	return errors


def _out_of_cycle_month_errors(run: AdvisoryRun) -> list[str]:
	effectivities = [
		row.effectivity
		for row in run.sources
		if row.result == RESULT_CHANGE and row.effectivity
	]
	if not effectivities or not run.payroll_month:
		return []
	earliest = min(effectivities)
	if not same_month(run.payroll_month, earliest):
		return [
			"An out-of-cycle run clears the month of its earliest effectivity "
			f"({month_label(earliest)})."
		]
	return []


def payroll_submit_block(
	*,
	company: str,
	start_date: date,
	end_date: date,
	linked: LinkedCheck | None,
	submitted_starts: Sequence[date],
	year_turn: Sequence[YearTurnCheck],
	open_effectivities: Sequence[OpenEffectivity],
) -> str | None:
	"""Why this Payroll Entry must wait, or None when it may be submitted.

	The first entry of a month needs the approved Monthly run. A cancelled
	run does not clear that wait. December and January also need an approved
	Year-turn run, with none of those still open; a cancelled Year-turn neither
	approves nor blocks. Any payroll whose period contains an effectivity on a
	run that is not Applied waits for that run.
	"""
	label = month_label(start_date)
	first = not any(same_month(start_date, opened) for opened in submitted_starts)
	if linked is not None and linked.cancelled:
		if first:
			return (
				f"Statutory Advisory Check {linked.name} is cancelled. "
				f"The first Payroll Entry of {label} needs an approved Monthly run."
			)
		linked = None
	if linked is not None:
		if linked.is_template:
			return (
				f"Statutory Advisory Check {linked.name} is the Auto Repeat template. "
				"Link the approved run."
			)
		if linked.company != company:
			return (
				f"Statutory Advisory Check {linked.name} is for {linked.company}, "
				f"not {company}."
			)
		if not same_month(linked.payroll_month, start_date):
			return (
				f"Statutory Advisory Check {linked.name} clears "
				f"{month_label(linked.payroll_month)}, not {label}."
			)
		if linked.status not in APPROVED_STATUSES:
			if first:
				return (
					f"The first Payroll Entry of {label} waits. "
					f"Statutory Advisory Check {linked.name} is still {linked.status}."
				)
			return (
				f"This payroll waits. Statutory Advisory Check {linked.name} "
				f"is still {linked.status}."
			)
	if first:
		if linked is None:
			return (
				f"The first Payroll Entry of {label} waits for an approved "
				"Statutory Advisory Check. Link advisory_check to the Monthly run "
				"for that month."
			)
		if linked.run_type != MONTHLY:
			return (
				"The first Payroll Entry of the month links to the Monthly "
				f"Statutory Advisory Check, not a {linked.run_type} run."
			)
	if _in_year_turn_window(start_date):
		matching = [
			row
			for row in year_turn
			if same_month(row.payroll_month, start_date) and not row.cancelled
		]
		still_open = [row for row in matching if row.status not in APPROVED_STATUSES]
		approved = [row for row in matching if row.status in APPROVED_STATUSES]
		if still_open:
			row = still_open[0]
			return (
				f"This {label} payroll waits. Year-turn Statutory Advisory Check "
				f"{row.name} is still {row.status}."
			)
		if not approved:
			return (
				f"This {label} payroll waits for an approved Year-turn "
				"Statutory Advisory Check."
			)
	for change in open_effectivities:
		if change.status in APPROVED_STATUSES:
			continue
		if start_date <= change.effectivity <= end_date:
			return (
				f"This payroll waits. Statutory Advisory Check {change.name} is still "
				f"{change.status}, and a change is effective {change.effectivity.isoformat()}, "
				"which falls in this payroll period."
			)
	return None
