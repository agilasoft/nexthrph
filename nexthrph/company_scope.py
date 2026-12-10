"""Names for records that Frappe stores once per site, scoped to one company.

Salary Structure, Payroll Period, and Income Tax Slab use a prompted name.
That name is the primary key. A name that omits the company makes a second
PHP company look already installed while the rows stay on the first company.
"""

from __future__ import annotations

NAME_LIMIT = 140


def company_record_name(label: str, company: str) -> str:
	company = (company or "").strip()
	if not company:
		raise ValueError("Company is required.")
	name = f"{label} - {company}"
	if len(name) > NAME_LIMIT:
		raise ValueError(
			f"{name} is longer than {NAME_LIMIT} characters. "
			"Shorten the company name before installing Philippine records."
		)
	return name


def structure_name(template_name: str, company: str) -> str:
	return company_record_name(template_name, company)


def payroll_period_name(year: int, company: str) -> str:
	return company_record_name(f"PH Calendar {year}", company)


def income_tax_slab_name(effective_from: object, company: str) -> str:
	return company_record_name(f"PH Compensation Tax {effective_from}", company)


def record_status(name_exists: bool, existing_company: str | None, company: str) -> str:
	"""How an installer should treat ``name``.

	``missing`` — create it for this company.
	``same`` — this company already has it.
	``other`` — the name exists for a different company. Do not treat that as done.
	"""
	if not name_exists:
		return "missing"
	if existing_company == company:
		return "same"
	return "other"
