"""Holiday list assignment guard. No proclamation date is added here."""

from __future__ import annotations


def require_complete_holiday_list(list_complete: object) -> None:
	"""Refuse an assignment while the fixed-date seed is still the whole list.

	``list_complete`` stays unchecked until the employer transcribes that year's
	proclamation. This function does not add Maundy Thursday, Good Friday, the
	Eid holidays, special non-working days, or a regional holiday.
	"""
	if not list_complete:
		raise ValueError(
			"This holiday list is not marked complete. The fixed-date seed is not a "
			"year's proclamation. Do not assign it until Proclamation Loaded is checked. "
			"No holiday date was added."
		)
