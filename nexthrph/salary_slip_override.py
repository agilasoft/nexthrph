"""Salary Slip subclass. Loaded only on a site that has Frappe HR.

Employee statutory shares already deducted this calendar year are added to the
annual exemption once, so Frappe's withholding sees a base net of those shares.
Future months' contributions are not estimated. December and separation
annualization is the true-up. The negative-net cap runs after the standard
validation and again before submit.
"""

from __future__ import annotations

from datetime import date

import frappe
from frappe.utils import flt, getdate
from hrms.payroll.doctype.salary_slip.salary_slip import SalarySlip

from nexthrph.slip_controls import apply_slip_controls

_STATUTORY = ("SSS_EE", "SSS_MPF_EE", "PHIC_EE", "HDMF_EE")


class PhilippineSalarySlip(SalarySlip):
	def validate(self) -> None:
		super().validate()
		message = apply_slip_controls(self)
		if message:
			frappe.throw(message)

	def get_total_exemption_amount(self):
		try:
			base = super().get_total_exemption_amount()
		except AttributeError:
			base = 0
		return flt(base) + flt(_statutory_this_year(self))


def before_submit(doc, method=None) -> None:
	message = apply_slip_controls(doc)
	if message:
		frappe.throw(message)


def _statutory_this_year(slip) -> float:
	current = 0
	for row in slip.get("deductions") or []:
		if row.abbr in _STATUTORY:
			current += flt(row.amount)
	if not slip.get("employee") or not slip.get("end_date"):
		return current
	end = getdate(slip.end_date)
	year_start = date(end.year, 1, 1)
	start = getdate(slip.start_date) if slip.get("start_date") else end
	previous = frappe.db.sql(
		"""
		select coalesce(sum(sd.amount), 0)
		from `tabSalary Detail` sd
		inner join `tabSalary Slip` ss on sd.parent = ss.name
		where ss.employee = %s
			and ss.docstatus = 1
			and ss.end_date >= %s
			and ss.end_date < %s
			and sd.parentfield = 'deductions'
			and sd.abbr in %s
		""",
		(slip.employee, year_start, start, _STATUTORY),
	)
	return current + flt(previous[0][0] if previous else 0)
