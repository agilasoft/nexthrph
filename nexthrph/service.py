"""Service length. A fraction of at least six anniversary months is one year."""

from __future__ import annotations

from datetime import date


def anniversary_months(start: date, end: date) -> int:
	if end < start:
		raise ValueError("end is before start")
	months = (end.year - start.year) * 12 + (end.month - start.month)
	if end.day < start.day:
		months -= 1
	return months


def credited_years(start: date, end: date) -> int:
	"""Labor Code fraction: at least six months counts as one whole year.

	The month count is anniversary months, not a count of 180 days.
	"""
	months = anniversary_months(start, end)
	years, remainder = divmod(months, 12)
	if remainder >= 6:
		years += 1
	return years


def served_at_least_one_month(start: date, end: date) -> bool:
	"""PD 851's one month, as an anniversary month or 30 inclusive days."""
	if end < start:
		return False
	if anniversary_months(start, end) >= 1:
		return True
	return (end - start).days + 1 >= 30


def age_on(born: date, on: date) -> int:
	if on < born:
		raise ValueError("date is before birth")
	years = on.year - born.year
	if (on.month, on.day) < (born.month, born.day):
		years -= 1
	return years
