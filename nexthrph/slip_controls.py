"""Apply the tax-base display and the negative-net cap to a salary slip document.

The document is duck-typed so tests do not need Frappe. Employer contributions
are left untouched. Loan shortfalls are written on the slip; loan balances in
another module are not changed.
"""

from __future__ import annotations

from decimal import Decimal

from nexthrph.money import money
from nexthrph.net_pay import cap_negative_net_pay
from nexthrph.tax import STATUTORY_EMPLOYEE, adjust_tax_base
from nexthrph.thirteenth import EarningLine

_SKIP_EARNING = ("do_not_include_in_total", "statistical_component")


def apply_slip_controls(doc: object) -> str | None:
	"""Return a message when the slip must not be submitted. Otherwise return None."""
	earnings_rows = list(getattr(doc, "earnings", []) or [])
	deduction_rows = list(getattr(doc, "deductions", []) or [])
	lines: list[EarningLine] = []
	for row in earnings_rows:
		if any(getattr(row, flag, 0) for flag in _SKIP_EARNING):
			continue
		lines.append(
			EarningLine(
				abbreviation=_abbr(row),
				amount=getattr(row, "amount", 0) or 0,
				tax_applicable=bool(getattr(row, "is_tax_applicable", 0)),
			)
		)

	deductions: dict[str, Decimal] = {}
	for row in deduction_rows:
		abbr = _abbr(row)
		deductions[abbr] = deductions.get(abbr, Decimal(0)) + money(getattr(row, "amount", 0) or 0)
		if abbr in STATUTORY_EMPLOYEE:
			lines.append(EarningLine(abbr, getattr(row, "amount", 0) or 0))

	base = adjust_tax_base(lines)
	_set(doc, "ph_adjusted_tax_base", base.adjusted_base)
	_set(doc, "ph_statutory_subtracted", base.statutory_employee)

	gross = getattr(doc, "gross_pay", None)
	if gross is None:
		gross = sum(
			(money(line.amount) for line in lines if line.abbreviation not in STATUTORY_EMPLOYEE),
			Decimal(0),
		)
	result = cap_negative_net_pay(gross, deductions)
	if not result.can_submit:
		return result.message

	_write_deductions(deduction_rows, result.deductions)
	total_deduction = sum(result.deductions.values(), Decimal(0))
	_set(doc, "total_deduction", total_deduction)
	_set(doc, "net_pay", result.net_pay)
	for field in ("rounded_total", "base_net_pay", "base_rounded_total"):
		if hasattr(doc, field):
			setattr(doc, field, result.net_pay)
	if hasattr(doc, "base_total_deduction"):
		doc.base_total_deduction = total_deduction
	if result.shortfall:
		_set(
			doc,
			"ph_deduction_shortfall",
			"\n".join(f"{key} {amount}" for key, amount in result.shortfall.items()),
		)
	else:
		_set(doc, "ph_deduction_shortfall", "")
	if result.needs_written_reason:
		_set(doc, "ph_net_pay_note", "Net pay is zero. Record a written reason before submit.")
	else:
		_set(doc, "ph_net_pay_note", "")
	return None


def _write_deductions(rows: list[object], kept: dict[str, Decimal]) -> None:
	grouped: dict[str, list[object]] = {}
	for row in rows:
		grouped.setdefault(_abbr(row), []).append(row)
	for abbr, group in grouped.items():
		if abbr not in kept:
			continue
		original = sum((money(getattr(row, "amount", 0) or 0) for row in group), Decimal(0))
		target = kept[abbr]
		reduction = original - target
		if reduction <= 0:
			continue
		for row in reversed(group):
			amount = money(getattr(row, "amount", 0) or 0)
			cut = min(amount, reduction)
			row.amount = amount - cut
			reduction -= cut
			if reduction <= 0:
				break


def _abbr(row: object) -> str:
	abbr = getattr(row, "abbr", None) or getattr(row, "abbreviation", None)
	if not abbr:
		raise ValueError("A salary detail row needs an abbreviation.")
	return str(abbr)


def _set(doc: object, field: str, value: object) -> None:
	try:
		setattr(doc, field, value)
	except (AttributeError, TypeError):
		return
