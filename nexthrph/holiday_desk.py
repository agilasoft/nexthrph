"""Stop a Holiday List Assignment while the proclamation is still unloaded."""

from __future__ import annotations

import frappe

from nexthrph.holiday_gate import require_complete_holiday_list


def before_holiday_list_assignment(doc, method=None) -> None:
	holiday_list = doc.get("holiday_list")
	if not holiday_list:
		frappe.throw("Holiday List Assignment needs a holiday list.")
	complete = frappe.db.get_value("Holiday List", holiday_list, "list_complete")
	try:
		require_complete_holiday_list(complete)
	except ValueError as exc:
		frappe.throw(str(exc))
