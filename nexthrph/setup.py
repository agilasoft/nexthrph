"""Create company-scoped drafts after the site has a Philippine company.

Does not submit salary structures, does not write contribution or tax amounts,
and does not assign the incomplete holiday list.
"""

from __future__ import annotations

import json
import os
from typing import Any

import frappe
from frappe.utils import getdate, today


def install_for_company(company: str) -> dict[str, Any]:
	"""Draft Structure A, the MWE variant, and the managerial variant.

	Also creates calendar-year Payroll Period and Leave Period rows for this
	year and the next. Leave periods are saved inactive.
	"""
	_require_company(company)
	created: dict[str, list[str]] = {
		"structures": [],
		"payroll_periods": [],
		"leave_periods": [],
	}
	already_present: dict[str, list[str]] = {
		"structures": [],
		"payroll_periods": [],
		"leave_periods": [],
	}
	skipped: list[str] = []

	for row in _load_json("salary_structures.json"):
		name = row["name"]
		if frappe.db.exists("Salary Structure", name):
			already_present["structures"].append(name)
			continue
		doc = frappe.get_doc(row)
		doc.company = company
		doc.insert(ignore_permissions=True)
		created["structures"].append(doc.name)

	year = getdate(today()).year
	for offset in (0, 1):
		y = year + offset
		start = f"{y}-01-01"
		end = f"{y}-12-31"
		period_name = f"PH Calendar {y}"
		_ensure_payroll_period(
			company, period_name, start, end, created, already_present, skipped
		)
		_ensure_leave_period(company, start, end, created, already_present, skipped)

	return {
		"created": created,
		"already_present": already_present,
		"skipped": skipped,
	}


def create_income_tax_slab_from_register(
	company: str, table_name: str | None = None
) -> dict[str, Any]:
	"""Copy transcribed PH Withholding Table rows onto a draft Income Tax Slab.

	Refuses when the register has no brackets. Does not invent a bracket and
	does not submit the slab. Standard Tax Exemption Amount is 0.
	"""
	_require_company(company)
	table = _get_withholding_table(table_name)
	if not table.brackets:
		frappe.throw(
			"PH Withholding Table has no brackets. Transcribe the current BIR "
			"table from bir.gov.ph before creating an Income Tax Slab."
		)
	if not table.effective_from or not table.issuance_ref:
		frappe.throw(
			"Set the BIR issuance reference and effective date on the withholding "
			"table before creating an Income Tax Slab."
		)
	if table.standard_tax_exemption_amount:
		frappe.throw("Standard Tax Exemption Amount must stay 0.")

	slab_name = f"PH Compensation Tax {table.effective_from}"
	if frappe.db.exists("Income Tax Slab", slab_name):
		return {"created": None, "already_present": slab_name}

	slabs = []
	for row in table.brackets:
		entry: dict[str, Any] = {
			"doctype": "Taxable Salary Slab",
			"from_amount": row.from_amount,
			"percent_deduction": row.percent_deduction,
		}
		if row.to_amount:
			entry["to_amount"] = row.to_amount
		slabs.append(entry)

	doc = frappe.get_doc(
		{
			"doctype": "Income Tax Slab",
			"name": slab_name,
			"company": company,
			"currency": "PHP",
			"effective_from": table.effective_from,
			"standard_tax_exemption_amount": 0,
			"allow_tax_exemption": 0,
			"tax_relief_limit": 0,
			"slabs": slabs,
		}
	)
	doc.insert(ignore_permissions=True)
	return {"created": doc.name, "already_present": None, "submitted": False}


def _require_company(company: str) -> None:
	if not company or not frappe.db.exists("Company", company):
		frappe.throw("Pass the name of a Company that already exists on this site.")
	currency = frappe.db.get_value("Company", company, "default_currency")
	if currency != "PHP":
		frappe.throw(
			"Set the company default currency to PHP before installing Philippine "
			"payroll records. This command does not change the currency for you."
		)


def _get_withholding_table(table_name: str | None):
	if table_name:
		return frappe.get_doc("PH Withholding Table", table_name)
	names = frappe.get_all("PH Withholding Table", pluck="name")
	if len(names) != 1:
		frappe.throw(
			"Pass table_name. This site does not have exactly one PH Withholding Table."
		)
	return frappe.get_doc("PH Withholding Table", names[0])


def _ensure_payroll_period(
	company: str,
	period_name: str,
	start: str,
	end: str,
	created: dict[str, list[str]],
	already_present: dict[str, list[str]],
	skipped: list[str],
) -> None:
	if frappe.db.exists("Payroll Period", period_name):
		already_present["payroll_periods"].append(period_name)
		return
	if _period_overlaps("Payroll Period", company, start, end):
		skipped.append(
			f"Payroll Period {period_name} overlaps an existing period for {company}."
		)
		return
	frappe.get_doc(
		{
			"doctype": "Payroll Period",
			"name": period_name,
			"company": company,
			"start_date": start,
			"end_date": end,
		}
	).insert(ignore_permissions=True)
	created["payroll_periods"].append(period_name)


def _ensure_leave_period(
	company: str,
	start: str,
	end: str,
	created: dict[str, list[str]],
	already_present: dict[str, list[str]],
	skipped: list[str],
) -> None:
	existing = frappe.db.get_value(
		"Leave Period",
		{"company": company, "from_date": start, "to_date": end},
		"name",
	)
	if existing:
		already_present["leave_periods"].append(existing)
		return
	if _period_overlaps("Leave Period", company, start, end):
		skipped.append(
			f"Leave Period {start} to {end} overlaps an existing period for {company}."
		)
		return
	doc = frappe.get_doc(
		{
			"doctype": "Leave Period",
			"company": company,
			"from_date": start,
			"to_date": end,
			"is_active": 0,
		}
	).insert(ignore_permissions=True)
	created["leave_periods"].append(doc.name)


_PERIOD_COLUMNS = {
	"Payroll Period": ("start_date", "end_date"),
	"Leave Period": ("from_date", "to_date"),
}


def _period_overlaps(doctype: str, company: str, start: str, end: str) -> list:
	start_field, end_field = _PERIOD_COLUMNS[doctype]
	return frappe.db.sql(
		f"""
		select name from `tab{doctype}`
		where company = %(company)s
		and (
			`{start_field}` between %(start)s and %(end)s
			or `{end_field}` between %(start)s and %(end)s
			or (`{start_field}` < %(start)s and `{end_field}` > %(end)s)
		)
		limit 1
		""",
		{"company": company, "start": start, "end": end},
	)


def _load_json(filename: str) -> Any:
	path = os.path.join(os.path.dirname(__file__), "data", filename)
	with open(path, encoding="utf-8") as handle:
		return json.load(handle)
