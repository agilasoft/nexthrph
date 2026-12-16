"""Load site records and apply the payroll calculators on submit.

No agency site is fetched. Wage-order amounts, the daily withholding grid,
Form 2316 coordinates, and the RMC No. 61-2024 alphalist widths are not read.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import frappe
from frappe.utils import get_datetime, getdate

from nexthrph.employer_choices import (
	PHILHEALTH_FULL_MONTH,
	PRIOR_TAXABLE,
	STATUTORY_SECOND_CUTOFF,
	require_payroll_input,
)
from nexthrph.payroll_submit import (
	AttendanceDay,
	DetailRow,
	PayrollPolicy,
	PriorSlip,
	SlipDraft,
	apply_slip,
	intervals_from_punches,
	meal_interval,
)
from nexthrph.sss_lookup import SSSRow
from nexthrph.tax import Bracket
from nexthrph.thirteenth import EarningLine

_TABLES = ("earnings", "deductions", "employer_contributions")
_COPIED_FIELDS = (
	"gross_pay",
	"base_gross_pay",
	"net_pay",
	"total_deduction",
	"rounded_total",
	"base_net_pay",
	"base_total_deduction",
	"base_rounded_total",
	"ph_adjusted_tax_base",
	"ph_statutory_subtracted",
	"ph_deduction_shortfall",
	"ph_net_pay_note",
	"ph_calculator_note",
)


def before_payroll_submit(doc, method=None) -> None:
	"""Recompute drafts already linked to this Payroll Entry before it submits."""
	if not doc.get("name"):
		return
	names = frappe.get_all(
		"Salary Slip",
		filters={"payroll_entry": doc.name, "docstatus": 0},
		pluck="name",
	)
	for name in names:
		slip = frappe.get_doc("Salary Slip", name)
		slip.save(ignore_permissions=True)


def apply_slip_on_validate(slip):
	"""Write calculator rows after Frappe rebuilds the slip.

	Returns whether December or final pay replaced withholding. Returns None when
	this slip is not on a payroll entry, so the caller leaves Frappe's totals alone.
	"""
	if slip.get("docstatus") not in (0, None):
		return
	# Standalone slips stay as the officer left them. Payroll Entry is the submit path.
	if not slip.get("payroll_entry"):
		return
	if not slip.get("employee") or not slip.get("start_date") or not slip.get("end_date") or not slip.get("company"):
		return
	try:
		draft = _draft_from_slip(slip)
		policy = _policy(slip.company)
		apply_slip(draft, policy, includes_thirteenth=_includes_thirteenth(slip))
		_copy_onto_slip(slip, draft)
	except (ValueError, NotImplementedError) as exc:
		frappe.throw(str(exc))
	return bool(getattr(draft, "withholding_replaced", False))


def _includes_thirteenth(slip) -> bool:
	entry = slip.get("payroll_entry")
	if not entry:
		return False
	return bool(frappe.db.get_value("Payroll Entry", entry, "includes_thirteenth"))


def _policy(company_name: str) -> PayrollPolicy:
	company = frappe.get_doc("Company", company_name)
	require_payroll_input(company.get("o6_payroll_input"))
	return PayrollPolicy(
		sss_rows=_sss_rows(),
		brackets=_brackets(),
		phic_premium_rate=_blank_none(company.get("phic_premium_rate")),
		phic_income_floor=_blank_none(company.get("phic_income_floor")),
		phic_income_ceiling=_blank_none(company.get("phic_income_ceiling")),
		phic_equal_sharing=_check(company, "phic_equal_sharing", True),
		phic_employee_share_percent=_blank_none(company.get("phic_employee_share_percent")),
		partial_month=company.get("o13_philhealth_partial_month") or PHILHEALTH_FULL_MONTH,
		hdmf_ee_rate_low=_blank_none(company.get("hdmf_ee_rate_low")),
		hdmf_ee_rate_high=_blank_none(company.get("hdmf_ee_rate_high")),
		hdmf_er_rate=_blank_none(company.get("hdmf_er_rate")),
		hdmf_fund_salary_threshold=_blank_none(company.get("hdmf_fund_salary_threshold")),
		hdmf_max_fund_salary=_blank_none(company.get("hdmf_max_fund_salary")),
		basket_amount=_blank_none(company.get("exclusion_basket_amount")),
		eemr_factor=int(company.get("eemr_factor") or 365),
		holiday_pay_covered=_check(company, "holiday_pay_covered", True),
		nd_covered=_check(company, "nd_covered", True),
		sss_compensation_includes_ot=_check(company, "sss_compensation_includes_ot", False),
		statutory_cutoff=company.get("statutory_cutoff") or STATUTORY_SECOND_CUTOFF,
		thirteenth_includes_cola=_check(company, "o11_thirteenth_includes_cola", False),
		thirteenth_for_managerial=_check(company, "o11_thirteenth_for_managerial", False),
		prior_employer_amount_basis=company.get("prior_employer_amount_basis") or PRIOR_TAXABLE,
		ordinary_hours=None if _check(company, "o4_compressed_workweek", False) else 8,
		compressed_workweek=_check(company, "o4_compressed_workweek", False),
	)


def _draft_from_slip(slip) -> SlipDraft:
	start = getdate(slip.start_date)
	end = getdate(slip.end_date)
	employee = frappe.get_doc("Employee", slip.employee)
	joining = employee.get("date_of_joining")
	relieving = employee.get("relieving_date")
	final_pay = bool(relieving and start <= getdate(relieving) <= end)
	if joining:
		service_start = getdate(joining)
		service_end = getdate(relieving) if relieving else end
	else:
		service_start = None
		service_end = None
	return SlipDraft(
		employee=slip.employee,
		start=start,
		end=end,
		pay_basis=employee.get("pay_basis") or None,
		labor_standards_class=employee.get("labor_standards_class") or None,
		is_mwe=bool(employee.get("is_mwe")),
		rank_for_13th=employee.get("rank_for_13th") or None,
		monthly_basic=_assignment_base(slip.employee, end),
		daily_rate=_blank_none(employee.get("daily_rate")),
		earnings=_copy_rows(slip, "earnings"),
		deductions=_copy_rows(slip, "deductions"),
		employer_contributions=_copy_rows(slip, "employer_contributions"),
		attendance=_attendance_days(employee, start, end),
		prior_slips=_prior_slips(slip, start, end),
		final_pay=final_pay,
		separation_ground=employee.get("separation_ground") or None,
		date_of_birth=getdate(employee.date_of_birth) if employee.get("date_of_birth") else None,
		service_start=service_start,
		service_end=service_end,
		previous_employer_compensation=employee.get("previous_employer_compensation"),
		previous_employer_gross=employee.get("previous_employer_gross_compensation"),
		previous_employer_tax_withheld=employee.get("previous_employer_tax_withheld"),
		gross_pay=slip.get("gross_pay"),
	)


def _copy_onto_slip(slip, draft: SlipDraft) -> None:
	for fieldname in _TABLES:
		_sync_table(slip, fieldname, getattr(draft, fieldname))
	for fieldname in _COPIED_FIELDS:
		if hasattr(draft, fieldname):
			value = getattr(draft, fieldname)
			if value is None and fieldname != "ph_calculator_note":
				continue
			try:
				slip.set(fieldname, value)
			except (AttributeError, TypeError):
				setattr(slip, fieldname, value)


def _sync_table(slip, fieldname: str, draft_rows: list) -> None:
	try:
		current = list(slip.get(fieldname) or [])
	except (AttributeError, KeyError) as exc:
		raise ValueError(
			f"Salary Slip has no {fieldname} table, so calculator lines for that table were not written."
		) from exc
	used = [False] * len(draft_rows)
	for row in current:
		abbr = _row_abbr(row)
		match = next(
			(index for index, draft_row in enumerate(draft_rows) if not used[index] and _row_abbr(draft_row) == abbr),
			None,
		)
		if match is None:
			slip.remove(row)
			continue
		used[match] = True
		draft_row = draft_rows[match]
		row.amount = draft_row.amount
		row.is_tax_applicable = getattr(draft_row, "is_tax_applicable", 0)
		if not row.get("salary_component") and getattr(draft_row, "salary_component", None):
			row.salary_component = draft_row.salary_component
	for index, draft_row in enumerate(draft_rows):
		if used[index]:
			continue
		slip.append(
			fieldname,
			{
				"salary_component": draft_row.salary_component,
				"abbr": draft_row.abbr,
				"amount": draft_row.amount,
				"is_tax_applicable": getattr(draft_row, "is_tax_applicable", 0),
				"depends_on_payment_days": 0,
			},
		)


def _copy_rows(slip, fieldname: str) -> list:
	copied = []
	try:
		source = slip.get(fieldname) or []
	except (AttributeError, KeyError):
		return copied
	for row in source:
		abbr = row.get("abbr") if hasattr(row, "get") else getattr(row, "abbr", None)
		if not abbr:
			continue
		amount = row.get("amount") if hasattr(row, "get") else getattr(row, "amount", 0)
		tax = row.get("is_tax_applicable") if hasattr(row, "get") else getattr(row, "is_tax_applicable", 0)
		component = row.get("salary_component") if hasattr(row, "get") else getattr(row, "salary_component", "")
		copied.append(DetailRow(abbr, amount or 0, bool(tax), component or ""))
	return copied


def _assignment_base(employee: str, end):
	if not frappe.db.exists("DocType", "Salary Structure Assignment"):
		return None
	rows = frappe.get_all(
		"Salary Structure Assignment",
		filters={"employee": employee, "docstatus": 1, "from_date": ["<=", end]},
		fields=["base", "from_date"],
		order_by="from_date desc",
		limit=1,
	)
	if not rows:
		return None
	return rows[0].get("base")


def _prior_slips(slip, start, end) -> list[PriorSlip]:
	year_start = start.replace(month=1, day=1)
	rows = frappe.db.sql(
		"""
		select ss.name, ss.start_date, ss.end_date, sd.parentfield, sd.abbr, sd.amount,
			sd.is_tax_applicable
		from `tabSalary Slip` ss
		inner join `tabSalary Detail` sd on sd.parent = ss.name
		where ss.employee = %s
			and ss.docstatus = 1
			and ss.end_date >= %s
			and ss.start_date < %s
			and ss.name != %s
		""",
		(slip.employee, year_start, start, slip.name or ""),
		as_dict=True,
	)
	grouped: dict[str, dict] = {}
	for row in rows:
		bucket = grouped.setdefault(
			row.name,
			{"start": getdate(row.start_date), "end": getdate(row.end_date), "earnings": [], "deductions": []},
		)
		if row.parentfield not in ("earnings", "deductions") or not row.abbr:
			continue
		line = EarningLine(row.abbr, row.amount or 0, tax_applicable=bool(row.is_tax_applicable))
		bucket[row.parentfield].append(line)
	return [
		PriorSlip(
			bucket["start"],
			bucket["end"],
			tuple(bucket["earnings"]),
			tuple(bucket["deductions"]),
		)
		for bucket in grouped.values()
	]


def _attendance_days(employee, start, end) -> list[AttendanceDay]:
	context_start = start - timedelta(days=14)
	holiday_list = employee.get("holiday_list")
	holidays = _holidays(holiday_list, context_start, end)
	attendance = _attendance(employee.name, context_start, end)
	punches = _punches(employee.name, context_start, end)
	meal_text = None
	if employee.get("default_shift"):
		meal_text = frappe.db.get_value("Shift Type", employee.default_shift, "unpaid_meal")
	days = []
	cursor = context_start
	while cursor <= end:
		marks = holidays.get(cursor, [])
		record = attendance.get(cursor)
		day_punches = punches.get(cursor, [])
		if not marks and record is None and not day_punches:
			cursor += timedelta(days=1)
			continue
		days.append(_day(cursor, marks, record, day_punches, meal_text))
		cursor += timedelta(days=1)
	return days


def _day(cursor, marks, record, day_punches, meal_text) -> AttendanceDay:
	classes = tuple(mark["holiday_class"] for mark in marks if mark.get("holiday_class"))
	weekly_off = any(mark.get("weekly_off") for mark in marks)
	intervals = intervals_from_punches(day_punches)
	meal = meal_interval(cursor, meal_text) if intervals else None
	status = (record or {}).get("status")
	worked = False
	paid_leave = False
	hours = None
	hours_known = False
	if intervals:
		worked = True
		hours_known = True
	elif status in ("Present", "Work From Home"):
		worked = True
		hours_known = False
	elif status == "Half Day":
		worked = True
		# Half of the ordinary eight-hour day. A compressed week never reaches this pricing.
		hours = 4
		hours_known = True
	elif status == "On Leave":
		worked = False
		hours = 0
		hours_known = True
		paid_leave = not _leave_without_pay((record or {}).get("leave_type"))
	elif status == "Absent":
		worked = False
		hours = 0
		hours_known = True
	elif marks and record is None:
		worked = False
		hours = 0
		hours_known = True
	return AttendanceDay(
		work_date=cursor,
		holiday_classes=classes,
		weekly_off=weekly_off,
		worked=worked,
		paid_leave=paid_leave,
		hours_worked=hours,
		worked_intervals=intervals or None,
		meal_intervals=(meal,) if meal else None,
		hours_known=hours_known,
	)


def _holidays(holiday_list, start, end) -> dict:
	if not holiday_list:
		return {}
	rows = frappe.get_all(
		"Holiday",
		filters={"parent": holiday_list, "holiday_date": ["between", [start, end]]},
		fields=["holiday_date", "weekly_off", "holiday_class"],
	)
	grouped: dict = {}
	for row in rows:
		grouped.setdefault(getdate(row.holiday_date), []).append(row)
	return grouped


def _attendance(employee: str, start, end) -> dict:
	if not frappe.db.exists("DocType", "Attendance"):
		return {}
	rows = frappe.get_all(
		"Attendance",
		filters={
			"employee": employee,
			"attendance_date": ["between", [start, end]],
			"docstatus": 1,
		},
		fields=["attendance_date", "status", "leave_type"],
	)
	return {getdate(row.attendance_date): row for row in rows}


def _punches(employee: str, start, end) -> dict:
	if not frappe.db.exists("DocType", "Employee Checkin"):
		return {}
	rows = frappe.get_all(
		"Employee Checkin",
		filters={"employee": employee, "time": ["between", [start, end + timedelta(days=1)]]},
		fields=["time", "log_type"],
		order_by="time asc",
	)
	grouped: dict = {}
	for row in rows:
		moment = get_datetime(row.time)
		if not isinstance(moment, datetime):
			continue
		grouped.setdefault(moment.date(), []).append((moment.replace(tzinfo=None), row.log_type or ""))
	return grouped


def _leave_without_pay(leave_type) -> bool:
	if not leave_type:
		return False
	return bool(frappe.db.get_value("Leave Type", leave_type, "is_lwp"))


def _sss_rows() -> list[SSSRow]:
	names = frappe.get_all("PH SSS Contribution Schedule", pluck="name")
	if not names:
		return []
	if len(names) != 1:
		raise ValueError(
			"PH SSS Contribution Schedule has more than one record. "
			"Payroll submit does not choose between them."
		)
	schedule = frappe.get_doc("PH SSS Contribution Schedule", names[0])
	return [
		SSSRow(
			compensation_from=row.compensation_from,
			compensation_to=row.compensation_to,
			monthly_salary_credit=row.monthly_salary_credit,
			employee_share=row.employee_share,
			employer_share=row.employer_share,
			ec=row.ec,
			mpf_employee=row.mpf_employee,
			mpf_employer=row.mpf_employer,
		)
		for row in schedule.rows
	]


def _brackets() -> list[Bracket]:
	names = frappe.get_all("PH Withholding Table", pluck="name")
	if not names:
		return []
	if len(names) != 1:
		raise ValueError(
			"PH Withholding Table has more than one record. Payroll submit does not choose between them."
		)
	table = frappe.get_doc("PH Withholding Table", names[0])
	return [
		Bracket(row.from_amount, row.to_amount, row.percent_deduction)
		for row in table.brackets
	]


def _blank_none(value):
	if value is None or value == "":
		return None
	return value


def _check(company, fieldname: str, default: bool) -> bool:
	value = company.get(fieldname)
	if value is None:
		return default
	return bool(value)


def _row_abbr(row) -> str:
	abbr = row.get("abbr") if hasattr(row, "get") else None
	return str(abbr or getattr(row, "abbr", ""))
