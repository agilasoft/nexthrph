"""Site hooks for the statutory advisory check. No page is fetched."""

from __future__ import annotations

from datetime import timedelta

import frappe
from frappe.utils import getdate, today

from nexthrph.advisory import (
	APPROVED_STATUSES,
	MONTHLY,
	YEAR_TURN,
	AdvisoryRun,
	LinkedCheck,
	OpenEffectivity,
	OpenedRun,
	RepeatPlan,
	SourceRow,
	YearTurnCheck,
	auto_repeat_plans,
	change_blocks_payroll,
	is_scheduled_open,
	payroll_submit_block,
	pin_target,
	shared_open_decision,
	template_run,
)

DOCTYPE = "Statutory Advisory Check"
CHILD = "Statutory Advisory Source"


def maintain_auto_repeats() -> None:
	"""Keep the Monthly and Year-turn Auto Repeats on the next real open date.

	Frappe's monthly scheduler steps one day when the repeat is still in its
	start month, so a repeat-on-day of 20 does not stay on the 20th by itself.
	This pins that date after the document is saved. Submit on creation stays off.
	"""
	if not frappe.db.exists("DocType", DOCTYPE):
		return
	if not frappe.db.exists("DocType", "Auto Repeat"):
		return
	opened = getdate(today())
	templates = {
		MONTHLY: _ensure_template(MONTHLY),
		YEAR_TURN: _ensure_template(YEAR_TURN),
	}
	for plan in auto_repeat_plans(opened):
		repeat_name = _ensure_repeat(plan, templates[plan.run_type])
		opened_today = _run_opened_on(plan.run_type, opened, repeat_name)
		if is_scheduled_open(plan.run_type, opened) and not opened_today:
			stored = frappe.db.get_value("Auto Repeat", repeat_name, "next_schedule_date")
			if not stored or getdate(stored) != opened:
				_insert_run(plan.run_type, opened, repeat_name)
				opened_today = True
		frappe.db.set_value(
			"Auto Repeat",
			repeat_name,
			"next_schedule_date",
			pin_target(plan.run_type, opened, opened_today=opened_today),
			update_modified=False,
		)


def before_payroll_submit(doc, method=None) -> None:
	if not doc.get("start_date") or not doc.get("end_date"):
		frappe.throw(
			"Set the payroll start and end dates before the statutory advisory check."
		)
	start = getdate(doc.start_date)
	end = getdate(doc.end_date)
	company = doc.company
	month_start = start.replace(day=1)
	if start.month == 12:
		month_end = start.replace(year=start.year + 1, month=1, day=1)
	else:
		month_end = start.replace(month=start.month + 1, day=1)
	last_day = month_end - timedelta(days=1)
	submitted = frappe.db.get_all(
		"Payroll Entry",
		filters={
			"company": company,
			"docstatus": 1,
			"start_date": ["between", [month_start, last_day]],
			"name": ["!=", doc.name],
		},
		pluck="start_date",
		ignore_permissions=True,
	)
	linked = _linked_check(doc.get("advisory_check"))
	year_turn = _year_turn_checks(company, month_start)
	effectivities = _open_effectivities(company, start, end)
	message = payroll_submit_block(
		company=company,
		start_date=start,
		end_date=end,
		linked=linked,
		submitted_starts=[getdate(value) for value in submitted],
		year_turn=year_turn,
		open_effectivities=effectivities,
	)
	if message:
		frappe.throw(message)


def _ensure_template(run_type: str) -> str:
	existing = frappe.db.get_value(
		DOCTYPE, {"is_template": 1, "run_type": run_type}, "name"
	)
	if existing:
		return existing
	run = template_run(run_type)
	doc = frappe.get_doc(_payload(run))
	doc.insert(ignore_permissions=True)
	return doc.name


def _ensure_repeat(plan: RepeatPlan, template_name: str) -> str:
	existing = frappe.db.get_value(
		"Auto Repeat",
		{"reference_doctype": DOCTYPE, "reference_document": template_name},
		"name",
	)
	payload = {
		"doctype": "Auto Repeat",
		"reference_doctype": DOCTYPE,
		"reference_document": template_name,
		"frequency": plan.frequency,
		"start_date": plan.start_date,
		"end_date": plan.end_date,
		"repeat_on_day": plan.repeat_on_day or 0,
		"submit_on_creation": 0,
		"disabled": 0,
		"repeat_on_days": [],
	}
	if plan.repeat_on_weekday:
		payload["repeat_on_days"] = [
			{"doctype": "Auto Repeat Day", "day": plan.repeat_on_weekday}
		]
	if existing:
		doc = frappe.get_doc("Auto Repeat", existing)
		if _repeat_matches(doc, plan):
			return doc.name
		doc.update(payload)
		doc.save(ignore_permissions=True)
		return doc.name
	doc = frappe.get_doc(payload)
	doc.insert(ignore_permissions=True)
	return doc.name


def _repeat_matches(doc, plan: RepeatPlan) -> bool:
	if doc.frequency != plan.frequency or int(doc.submit_on_creation or 0) or int(doc.disabled or 0):
		return False
	if plan.repeat_on_day and int(doc.repeat_on_day or 0) != plan.repeat_on_day:
		return False
	stored_end = getdate(doc.end_date) if doc.end_date else None
	if stored_end != plan.end_date:
		return False
	if plan.repeat_on_weekday:
		days = [row.day for row in doc.repeat_on_days or []]
		if days != [plan.repeat_on_weekday]:
			return False
	stored_start = getdate(doc.start_date) if doc.start_date else None
	if plan.end_date is None:
		return stored_start == plan.start_date
	return bool(stored_start and plan.start_date <= stored_start <= plan.end_date)


def _insert_run(run_type: str, opened, repeat_name: str) -> None:
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"run_type": run_type,
			"opened_on": opened,
			"status": "Draft",
			"is_template": 0,
			"auto_repeat": repeat_name,
		}
	)
	doc.insert(ignore_permissions=True)
	# The field is read-only on the form. Keep the link so a later pass can
	# tell this shared copy from a manual run opened the same day.
	doc.db_set("auto_repeat", repeat_name, update_modified=False)


def _run_opened_on(run_type: str, opened, repeat_name: str) -> bool:
	"""True when today's shared run already exists for this Auto Repeat."""
	rows = frappe.db.get_all(
		DOCTYPE,
		filters={"run_type": run_type, "opened_on": opened, "is_template": 0},
		fields=["name", "auto_repeat", "company", "payroll_month"],
		order_by="creation asc",
		ignore_permissions=True,
	)
	opened_runs = [
		OpenedRun(
			name=row.name,
			auto_repeat=row.auto_repeat or "",
			company=row.company or "",
			payroll_month=getdate(row.payroll_month) if row.payroll_month else None,
		)
		for row in rows
	]
	already_open, claim = shared_open_decision(
		opened_runs,
		run_type=run_type,
		opened_on=opened,
		repeat_name=repeat_name,
	)
	if claim:
		frappe.db.set_value(
			DOCTYPE,
			claim,
			"auto_repeat",
			repeat_name,
			update_modified=False,
		)
	return already_open


def _linked_check(name: str | None) -> LinkedCheck | None:
	if not name or not frappe.db.exists(DOCTYPE, name):
		return None
	row = frappe.db.get_value(
		DOCTYPE,
		name,
		[
			"name",
			"company",
			"run_type",
			"payroll_month",
			"status",
			"is_template",
			"docstatus",
		],
		as_dict=True,
	)
	if not row or not row.payroll_month:
		return None
	return LinkedCheck(
		name=row.name,
		company=row.company or "",
		run_type=row.run_type,
		payroll_month=getdate(row.payroll_month),
		status=row.status,
		is_template=bool(row.is_template),
		cancelled=int(row.docstatus or 0) == 2,
	)


def _year_turn_checks(company: str, payroll_month) -> list[YearTurnCheck]:
	rows = frappe.db.get_all(
		DOCTYPE,
		filters={
			"company": company,
			"run_type": YEAR_TURN,
			"is_template": 0,
			"payroll_month": payroll_month,
		},
		fields=["name", "status", "payroll_month", "docstatus"],
		ignore_permissions=True,
	)
	return [
		YearTurnCheck(
			name=row.name,
			status=row.status,
			payroll_month=getdate(row.payroll_month),
			cancelled=int(row.docstatus or 0) == 2,
		)
		for row in rows
		if row.payroll_month
	]


def _open_effectivities(company: str, start, end) -> list[OpenEffectivity]:
	parents = frappe.db.get_all(
		DOCTYPE,
		filters={
			"is_template": 0,
			"status": ["not in", list(APPROVED_STATUSES)],
			"docstatus": ["<", 2],
		},
		fields=["name", "status", "company"],
		ignore_permissions=True,
	)
	parents = [
		row for row in parents if change_blocks_payroll(row.company, company)
	]
	if not parents:
		return []
	by_name = {row.name: row.status for row in parents}
	children = frappe.db.get_all(
		CHILD,
		filters={
			"parent": ["in", list(by_name)],
			"parenttype": DOCTYPE,
			"result": "Change",
			"effectivity": ["between", [start, end]],
		},
		fields=["parent", "effectivity"],
		ignore_permissions=True,
	)
	found = []
	for child in children:
		if not child.effectivity:
			continue
		found.append(
			OpenEffectivity(
				name=child.parent,
				status=by_name[child.parent],
				effectivity=getdate(child.effectivity),
			)
		)
	return found


def _payload(run: AdvisoryRun) -> dict:
	return {
		"doctype": DOCTYPE,
		"run_type": run.run_type,
		"status": run.status,
		"is_template": 1 if run.is_template else 0,
		"company": run.company or None,
		"payroll_month": run.payroll_month,
		"opened_on": run.opened_on,
		"prepared_by": run.prepared_by or None,
		"approved_by": run.approved_by or None,
		"first_open_period": run.first_open_period,
		"sources": [_source_payload(row) for row in run.sources],
	}


def _source_payload(row: SourceRow) -> dict:
	return {
		"doctype": CHILD,
		"source": row.source,
		"url": row.url,
		"tables": row.tables,
		"previous_issuance": row.previous_issuance,
		"issuance_seen": row.issuance_seen,
		"result": row.result,
		"effectivity": row.effectivity,
		"attachment": row.attachment,
		"objects_updated": row.objects_updated,
	}
