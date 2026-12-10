"""Filing extracts. Layouts follow the package's column lists. Numeric tables are the rows the caller passes in.

These files are not submitted anywhere. BIR, SSS, PhilHealth, and Pag-IBIG are filed
on each agency's own site. Due dates are not stored here. The alphalist positional
.DAT layout and a bank's proprietary format are not invented.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from nexthrph.money import ZERO, centavo, money, require_non_negative
from nexthrph.readings import reading_ids


@dataclass
class FilingRow:
	employee_name: str
	month: str = ""
	tin: str = ""
	sss_number: str = ""
	philhealth_number: str = ""
	pagibig_mid: str = ""
	address: str = ""
	birth_date: date | None = None
	employment_from: date | None = None
	employment_to: date | None = None
	gross_compensation: object = 0
	de_minimis: object = 0
	nontaxable_benefits: object = 0
	statutory_employee: object = 0
	mwe_exempt: object = 0
	taxable_compensation: object = 0
	wht: object = 0
	is_mwe: bool = False
	monthly_basic: object = 0
	msc_compensation: object = 0
	monthly_salary_credit: object = None
	sss_ee: object = 0
	sss_er: object = 0
	sss_ec: object = 0
	mpf_ee: object = 0
	mpf_er: object = 0
	phic_ee: object = 0
	phic_er: object = 0
	hdmf_ee: object = 0
	hdmf_er: object = 0
	fund_salary: object = 0
	separated_on: date | None = None
	previous_employer_tin: str = ""
	previous_employer_name: str = ""
	previous_employer_compensation: object = 0
	previous_employer_tax_withheld: object = 0
	substituted_filing: bool = False
	bank_name: str = ""
	account_number: str = ""
	account_name: str = ""
	net_pay: object = 0
	reference: str = ""
	thirteenth: object = 0


@dataclass(frozen=True)
class GeneratedFile:
	title: str
	text: str
	rows: list[dict[str, str]]
	trailer: dict[str, str]
	tie_out_ok: bool
	differences: tuple[str, ...]
	readings: tuple[str, ...]
	blocked: tuple[str, ...] = field(default_factory=tuple)


def bir_1601c_support(
	rows: list[FilingRow],
	*,
	employer_tin: str,
	employer_name: str,
	month: str,
) -> GeneratedFile:
	"""Monthly support sheet. Gross minus the non-taxable items equals taxable compensation."""
	differences: list[str] = []
	detail = []
	totals = {key: Decimal(0) for key in _1601_FIELDS}
	for index, row in enumerate(rows, start=1):
		computed = _taxable_from_parts(row)
		stated = money(row.taxable_compensation)
		if centavo(computed) != centavo(stated):
			differences.append(
				f"Row {index} {row.employee_name}: stated taxable {centavo(stated)} "
				f"does not equal the form lines {centavo(computed)}."
			)
		item = {
			"employee_name": row.employee_name,
			"tin": row.tin,
			"gross_compensation": _peso(row.gross_compensation),
			"non_taxable_de_minimis": _peso(row.de_minimis),
			"non_taxable_13th_and_other_benefits": _peso(row.nontaxable_benefits),
			"employee_sss_philhealth_pagibig": _peso(row.statutory_employee),
			"mwe_exempt_pay": _peso(row.mwe_exempt),
			"taxable_compensation": _peso(computed),
			"tax_withheld": _peso(row.wht),
		}
		detail.append(item)
		for key, value in item.items():
			if key in totals:
				totals[key] += money(value)
	lines = [
		"# BIR Form 1601-C support. File the return in eBIRForms or eFPS. This file is not the return.",
		"# Due date: the current BIR calendar for the employer's eFPS group. No due date is stored here.",
		f"# Employer: {employer_name} TIN {employer_tin} Month {month}",
	]
	text = _csv(lines, list(detail[0]) if detail else list(_1601_FIELDS), detail)
	trailer = {key: _peso(value) for key, value in totals.items()}
	text += _trailer(trailer)
	return GeneratedFile(
		title="1601-C support",
		text=text,
		rows=detail,
		trailer=trailer,
		tie_out_ok=not differences,
		differences=tuple(differences),
		readings=(),
	)


def bir_2316(
	rows: list[FilingRow],
	*,
	employer_tin: str,
	employer_name: str,
	year: int,
) -> GeneratedFile:
	"""Field list for the current 2316. Not an ENCS coordinate layout."""
	detail = []
	for row in rows:
		detail.append(
			{
				"year": str(year),
				"employee_name": row.employee_name,
				"employee_tin": row.tin,
				"address": row.address,
				"birth_date": _date(row.birth_date),
				"employment_from": _date(row.employment_from),
				"employment_to": _date(row.employment_to),
				"employer_name": employer_name,
				"employer_tin": employer_tin,
				"gross_compensation": _peso(row.gross_compensation),
				"non_taxable_de_minimis": _peso(row.de_minimis),
				"non_taxable_13th_and_other_benefits": _peso(row.nontaxable_benefits),
				"employee_statutory": _peso(row.statutory_employee),
				"mwe_exempt_pay": _peso(row.mwe_exempt),
				"taxable_compensation": _peso(row.taxable_compensation),
				"tax_withheld": _peso(row.wht),
				"previous_employer_name": row.previous_employer_name,
				"previous_employer_tin": row.previous_employer_tin,
				"previous_employer_compensation": _peso(row.previous_employer_compensation),
				"previous_employer_tax_withheld": _peso(row.previous_employer_tax_withheld),
				"substituted_filing": "1" if row.substituted_filing else "0",
				"is_mwe": "1" if row.is_mwe else "0",
				"separated_on": _date(row.separated_on),
			}
		)
	header = [
		"# BIR Form 2316 field list for the current ENCS. Rebuild the print format when BIR revises the form.",
		"# This file is not a substitute for the signed certificate.",
	]
	columns = list(detail[0]) if detail else ["year", "employee_name"]
	return GeneratedFile(
		title="2316",
		text=_csv(header, columns, detail),
		rows=detail,
		trailer={"employees": str(len(detail)), "tax_withheld": _peso(sum((money(row.wht) for row in rows), ZERO))},
		tie_out_ok=True,
		differences=(),
		readings=reading_ids("PREVIOUS_EMPLOYER_LINE"),
	)


def bir_alphalist(
	rows: list[FilingRow],
	*,
	year: int,
) -> dict[str, GeneratedFile]:
	"""One column file per schedule the package names. Not a positional .DAT."""
	schedules: dict[str, list[FilingRow]] = {
		"as_of_31_december_no_previous_employer": [],
		"with_previous_employer": [],
		"terminated_before_31_december": [],
		"exempt_minimum_wage": [],
	}
	for row in rows:
		schedules[_schedule(row, year)].append(row)
	files = {}
	for name, group in schedules.items():
		detail = [_alphalist_row(row) for row in group]
		columns = list(detail[0]) if detail else list(_ALPHALIST_COLUMNS)
		header = [
			f"# Alphalist schedule {name} for {year}.",
			"# Positional .DAT layout is not in this file. Map these columns to the current BIR data-entry layout.",
		]
		files[name] = GeneratedFile(
			title=name,
			text=_csv(header, columns, detail),
			rows=detail,
			trailer={"employees": str(len(detail))},
			tie_out_ok=True,
			differences=(),
			readings=reading_ids("MWE_ON_EXEMPT_SCHEDULE"),
		)
	files["fringe_benefits"] = GeneratedFile(
		title="fringe_benefits",
		text="# Fringe benefits of managerial staff are not compensation and are not generated from the salary slip.\n",
		rows=[],
		trailer={"employees": "0"},
		tie_out_ok=True,
		differences=(),
		readings=(),
	)
	return files


def sss_collection_list(rows: list[FilingRow], *, month: str) -> GeneratedFile:
	columns = [
		"sss_number",
		"employee_name",
		"compensation_for_msc",
		"monthly_salary_credit",
		"sss_ee",
		"sss_er",
		"sss_ec",
		"mpf_ee",
		"mpf_er",
		"month",
	]
	detail = []
	for row in rows:
		detail.append(
			{
				"sss_number": row.sss_number,
				"employee_name": row.employee_name,
				"compensation_for_msc": _peso(row.msc_compensation),
				"monthly_salary_credit": "" if row.monthly_salary_credit is None else _peso(row.monthly_salary_credit),
				"sss_ee": _peso(row.sss_ee),
				"sss_er": _peso(row.sss_er),
				"sss_ec": _peso(row.sss_ec),
				"mpf_ee": _peso(row.mpf_ee),
				"mpf_er": _peso(row.mpf_er),
				"month": month,
			}
		)
	return _agency_file(
		"SSS collection list",
		columns,
		detail,
		"# SSS collection list in the package's column order. Upload through My.SSS. No due date is stored here.",
		reading_ids("SSS_COMPENSATION_BASIC_ONLY"),
	)


def philhealth_rf1(rows: list[FilingRow], *, month: str) -> GeneratedFile:
	columns = ["philhealth_number", "employee_name", "monthly_basic", "phic_ee", "phic_er", "month"]
	detail = [
		{
			"philhealth_number": row.philhealth_number,
			"employee_name": row.employee_name,
			"monthly_basic": _peso(row.monthly_basic),
			"phic_ee": _peso(row.phic_ee),
			"phic_er": _peso(row.phic_er),
			"month": month,
		}
		for row in rows
	]
	return _agency_file(
		"PhilHealth RF-1 / SPA",
		columns,
		detail,
		"# PhilHealth remittance list. Monthly basic is the figure used, not payment-days basic. Confirm whether EPRS still calls the file RF-1, SPA, or both.",
		(),
	)


def pagibig_mcrf(rows: list[FilingRow], *, month: str) -> GeneratedFile:
	columns = ["pagibig_mid", "employee_name", "fund_salary", "hdmf_ee", "hdmf_er", "month"]
	detail = [
		{
			"pagibig_mid": row.pagibig_mid,
			"employee_name": row.employee_name,
			"fund_salary": _peso(row.fund_salary),
			"hdmf_ee": _peso(row.hdmf_ee),
			"hdmf_er": _peso(row.hdmf_er),
			"month": month,
		}
		for row in rows
	]
	return _agency_file(
		"Pag-IBIG MCRF",
		columns,
		detail,
		"# Pag-IBIG membership savings list. Confirm the current form name on Virtual Pag-IBIG. The employer share is not an employee deduction.",
		(),
	)


def dole_thirteenth_month(
	rows: list[FilingRow],
	*,
	establishment_name: str,
	establishment_address: str,
) -> GeneratedFile:
	columns = ["employee_name", "thirteenth_month", "establishment_name", "establishment_address"]
	detail = [
		{
			"employee_name": row.employee_name,
			"thirteenth_month": _peso(row.thirteenth),
			"establishment_name": establishment_name,
			"establishment_address": establishment_address,
		}
		for row in rows
	]
	return _agency_file(
		"DOLE 13th-month list",
		columns,
		detail,
		"# List for the DOLE Establishment Report System. Filing is on reports.dole.gov.ph, not later than 15 January, confirmed on that site.",
		(),
	)


def bank_advice(rows: list[FilingRow], *, batch_reference: str) -> GeneratedFile:
	"""Generic advice: bank, account number, account name, net pay, reference.

	A BDO, BPI, UnionBank, or Metrobank layout is not generated. O18 stays open
	until that bank's spec is attached.
	"""
	columns = ["bank_name", "account_number", "account_name", "amount", "reference"]
	detail = []
	blocked = []
	for index, row in enumerate(rows, start=1):
		account_name = row.account_name or row.employee_name
		reference = row.reference or batch_reference
		amount = money(row.net_pay)
		problems = []
		if not row.bank_name:
			problems.append("bank name")
		if not row.account_number:
			problems.append("account number")
		if not account_name:
			problems.append("account name")
		if amount < 0:
			problems.append("negative net pay")
		if problems:
			blocked.append(f"Row {index} {row.employee_name}: missing or unusable {', '.join(problems)}.")
			continue
		detail.append(
			{
				"bank_name": row.bank_name,
				"account_number": row.account_number,
				"account_name": account_name,
				"amount": _peso(amount),
				"reference": reference,
			}
		)
	header = [
		"# Bank advice. Amount is net pay. This is not a proprietary bank layout.",
		f"# Batch {batch_reference}",
	]
	text = _csv(header, columns, detail)
	total = sum((money(item["amount"]) for item in detail), ZERO)
	trailer = {"count": str(len(detail)), "amount": _peso(total)}
	text += _trailer(trailer)
	return GeneratedFile(
		title="Bank advice",
		text=text,
		rows=detail,
		trailer=trailer,
		tie_out_ok=not blocked,
		differences=tuple(blocked),
		readings=(),
		blocked=tuple(blocked),
	)


_1601_FIELDS = (
	"gross_compensation",
	"non_taxable_de_minimis",
	"non_taxable_13th_and_other_benefits",
	"employee_sss_philhealth_pagibig",
	"mwe_exempt_pay",
	"taxable_compensation",
	"tax_withheld",
)

_ALPHALIST_COLUMNS = (
	"employee_name",
	"tin",
	"gross_compensation",
	"taxable_compensation",
	"tax_withheld",
	"is_mwe",
	"separated_on",
	"previous_employer_tin",
	"substituted_filing",
)


def _taxable_from_parts(row: FilingRow) -> Decimal:
	value = (
		money(row.gross_compensation)
		- money(row.de_minimis)
		- money(row.nontaxable_benefits)
		- money(row.statutory_employee)
		- money(row.mwe_exempt)
	)
	return require_non_negative(value, "taxable compensation")


def _schedule(row: FilingRow, year: int) -> str:
	if row.is_mwe:
		return "exempt_minimum_wage"
	if row.separated_on is not None and row.separated_on < date(year, 12, 31):
		return "terminated_before_31_december"
	if row.previous_employer_tin or money(row.previous_employer_compensation) > 0:
		return "with_previous_employer"
	return "as_of_31_december_no_previous_employer"


def _alphalist_row(row: FilingRow) -> dict[str, str]:
	return {
		"employee_name": row.employee_name,
		"tin": row.tin,
		"gross_compensation": _peso(row.gross_compensation),
		"taxable_compensation": _peso(row.taxable_compensation),
		"tax_withheld": _peso(row.wht),
		"is_mwe": "1" if row.is_mwe else "0",
		"separated_on": _date(row.separated_on),
		"previous_employer_tin": row.previous_employer_tin,
		"substituted_filing": "1" if row.substituted_filing else "0",
	}


def _agency_file(title, columns, detail, comment, readings) -> GeneratedFile:
	text = _csv([comment], columns, detail)
	amount_keys = [key for key in columns if key not in ("employee_name", "month", "sss_number", "philhealth_number", "pagibig_mid", "establishment_name", "establishment_address")]
	trailer = {"count": str(len(detail))}
	for key in amount_keys:
		if detail and _looks_numeric(detail[0][key]):
			trailer[key] = _peso(sum((money(item[key] or 0) for item in detail), ZERO))
	text += _trailer(trailer)
	return GeneratedFile(
		title=title,
		text=text,
		rows=detail,
		trailer=trailer,
		tie_out_ok=True,
		differences=(),
		readings=readings,
	)


def _looks_numeric(value: str) -> bool:
	if value == "":
		return False
	try:
		money(value)
	except (ValueError, ArithmeticError):
		return False
	return True


def _peso(value: object) -> str:
	return format(centavo(money(value)), "f")


def _date(value: date | None) -> str:
	return "" if value is None else value.isoformat()


def _csv(comments: list[str], columns: list[str], detail: list[dict[str, str]]) -> str:
	buffer = io.StringIO()
	for line in comments:
		buffer.write(line + "\n")
	writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
	writer.writeheader()
	for row in detail:
		writer.writerow(row)
	return buffer.getvalue()


def _trailer(trailer: dict[str, str]) -> str:
	parts = [f"{key}={value}" for key, value in trailer.items()]
	return "# TOTAL " + " ".join(parts) + "\n"
