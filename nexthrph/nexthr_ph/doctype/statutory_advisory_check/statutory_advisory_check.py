"""Desk controller. Rules live in nexthrph.advisory so tests need no site."""

from __future__ import annotations

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, today

from nexthrph.advisory import (
	DRAFT,
	IN_REVIEW,
	SOURCES,
	AdvisoryRun,
	SourceRow,
	APPROVED_STATUSES,
	assign_actors,
	as_date,
	baseline_previous,
	month_start,
	normalize_run,
	payroll_month_for,
	previous_from_approved,
	validate_run,
	with_previous,
)


class StatutoryAdvisoryCheck(Document):
	def before_insert(self) -> None:
		if getattr(self.flags, "discard_unscheduled_repeat", False):
			return
		if self.is_template:
			self.status = DRAFT
			self._ensure_rows(baseline_previous())
			return
		if not self.opened_on:
			self.opened_on = getdate(today())
		opened = getdate(self.opened_on)
		if self.payroll_month:
			self.payroll_month = month_start(getdate(self.payroll_month))
		elif self.run_type:
			self.payroll_month = payroll_month_for(self.run_type, opened)
		expected = self._expected_previous()
		self._ensure_rows(expected)
		for row in self.sources or []:
			row.previous_issuance = expected.get(row.source, "")

	def on_recurring(self, reference_doc, auto_repeat_doc) -> None:
		from nexthrph.advisory import is_scheduled_open

		schedule = getdate(auto_repeat_doc.next_schedule_date)
		self.run_type = reference_doc.run_type
		self.opened_on = schedule
		self.payroll_month = payroll_month_for(self.run_type, schedule)
		self.status = DRAFT
		self.is_template = 0
		self.prepared_by = None
		self.approved_by = None
		self.first_open_period = None
		self.company = reference_doc.get("company")
		for row in self.sources or []:
			row.result = "Not opened"
			row.issuance_seen = None
			row.effectivity = None
			row.attachment = None
			row.objects_updated = None
		if not is_scheduled_open(self.run_type, schedule):
			self.flags.discard_unscheduled_repeat = True
			self.flags.muted_for_discard = True
			frappe.flags.mute_emails = True

	def after_insert(self) -> None:
		if not getattr(self.flags, "discard_unscheduled_repeat", False):
			return
		frappe.delete_doc(
			self.doctype,
			self.name,
			force=1,
			ignore_permissions=True,
			ignore_on_trash=True,
		)
		if getattr(self.flags, "muted_for_discard", False):
			frappe.flags.mute_emails = False

	def validate(self) -> None:
		if getattr(self.flags, "discard_unscheduled_repeat", False):
			return
		run = _from_doc(self)
		run = normalize_run(run)
		expected = None if run.is_template else self._expected_previous()
		company_changed = False
		status_changed = False
		if not self.is_new():
			company_changed = bool(self.has_value_changed("company"))
			status_changed = bool(self.has_value_changed("status"))
		if expected is not None and (self.is_new() or company_changed):
			run = with_previous(run, expected)
		claim_preparer = run.status == IN_REVIEW and (self.is_new() or status_changed)
		claim_approver = run.status in APPROVED_STATUSES and not run.approved_by
		run = assign_actors(
			run,
			_session_user(),
			claim_preparer=claim_preparer,
			claim_approver=claim_approver,
		)
		_write_run(self, run)
		errors = validate_run(run, expected)
		if errors:
			frappe.throw("\n".join(errors))

	def _expected_previous(self) -> dict[str, str]:
		if not self.company:
			return baseline_previous()
		latest = _latest_approved_name(self.company, None if self.is_new() else self.name)
		if not latest:
			return baseline_previous()
		rows = frappe.db.get_all(
			"Statutory Advisory Source",
			filters={"parent": latest, "parenttype": "Statutory Advisory Check"},
			fields=["source", "issuance_seen", "previous_issuance"],
			ignore_permissions=True,
		)
		return previous_from_approved(
			tuple(
				SourceRow(
					source=row.source,
					issuance_seen=row.issuance_seen or "",
					previous_issuance=row.previous_issuance or "",
				)
				for row in rows
			)
		)

	def _ensure_rows(self, previous: dict[str, str]) -> None:
		present = {row.source for row in self.sources or []}
		for spec in SOURCES:
			if spec.source in present:
				for row in self.sources:
					if row.source == spec.source:
						row.url = spec.url
						row.tables = spec.tables
						if not row.result:
							row.result = "Not opened"
				continue
			self.append(
				"sources",
				{
					"source": spec.source,
					"url": spec.url,
					"tables": spec.tables,
					"previous_issuance": previous.get(spec.source, ""),
					"result": "Not opened",
				},
			)


def _latest_approved_name(company: str, exclude: str | None) -> str | None:
	filters: dict = {
		"company": company,
		"is_template": 0,
		"status": ["in", list(APPROVED_STATUSES)],
		"docstatus": 1,
	}
	if exclude:
		filters["name"] = ["!=", exclude]
	rows = frappe.db.get_all(
		"Statutory Advisory Check",
		filters=filters,
		fields=["name"],
		order_by="payroll_month desc, opened_on desc",
		limit=1,
		ignore_permissions=True,
	)
	if not rows:
		return None
	return rows[0].name


def _session_user() -> str | None:
	user = getattr(getattr(frappe, "session", None), "user", None)
	if not user or user == "Guest":
		return None
	return user


def _from_doc(doc) -> AdvisoryRun:
	sources = []
	for row in doc.sources or []:
		sources.append(
			SourceRow(
				source=row.source or "",
				url=row.url or "",
				tables=row.tables or "",
				previous_issuance=row.previous_issuance or "",
				issuance_seen=row.issuance_seen or "",
				result=row.result or "Not opened",
				effectivity=as_date(row.effectivity),
				attachment=row.attachment or "",
				objects_updated=row.objects_updated or "",
			)
		)
	return AdvisoryRun(
		run_type=doc.run_type or "",
		status=doc.status or DRAFT,
		payroll_month=as_date(doc.payroll_month),
		opened_on=as_date(doc.opened_on),
		company=doc.company or "",
		prepared_by=doc.prepared_by or "",
		approved_by=doc.approved_by or "",
		first_open_period=as_date(doc.first_open_period),
		is_template=bool(doc.is_template),
		sources=tuple(sources),
	)


def _write_run(doc, run: AdvisoryRun) -> None:
	doc.run_type = run.run_type
	doc.status = run.status
	doc.payroll_month = run.payroll_month
	doc.opened_on = run.opened_on
	doc.company = run.company or None
	doc.prepared_by = run.prepared_by or None
	doc.approved_by = run.approved_by or None
	doc.first_open_period = run.first_open_period
	doc.is_template = 1 if run.is_template else 0
	by_source = {row.source: row for row in run.sources}
	for child in doc.sources or []:
		row = by_source.get(child.source)
		if row is None:
			continue
		child.url = row.url
		child.tables = row.tables
		child.previous_issuance = row.previous_issuance
		child.issuance_seen = row.issuance_seen
		child.result = row.result
		child.effectivity = row.effectivity
		child.attachment = row.attachment
		child.objects_updated = row.objects_updated
