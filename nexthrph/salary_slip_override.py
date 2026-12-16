"""Salary Slip subclass. Loaded only on a site that has Frappe HR.

Employee statutory shares already deducted this calendar year are added to the
annual exemption once, so Frappe's withholding sees a base net of those shares.
Future months' contributions are not estimated. After Frappe rebuilds the slip,
payroll submit writes DOLE premiums, statutory shares, 13th-month pay when the
run includes it, and the December or separation true-up. The negative-net cap
runs after that and again before submit.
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
		from nexthrph.payroll_desk import apply_slip_on_validate

		# None means this slip is not part of a payroll entry, so the calculators stay off it.
		withholding_replaced = apply_slip_on_validate(self)
		if withholding_replaced is not None:
			# Premiums are on the slip only after the rebuild above. Recompute Frappe's
			# slab from those rows, unless December or final pay already replaced WHT.
			refresher = self.set_net_pay if withholding_replaced else self.calculate_net_pay
			refresher()
		message = apply_slip_controls(self)
		if message:
			frappe.throw(message)
		if withholding_replaced is not None:
			self.compute_year_to_date()
			self.compute_month_to_date()
			self.compute_component_wise_year_to_date()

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
