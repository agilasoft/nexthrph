"""Filing extracts. Column files follow the package. Positional files follow a versioned layout.

These files are not submitted anywhere. BIR, SSS, PhilHealth, and Pag-IBIG are filed
on each agency's own site. Due dates are not stored here. The positional 1604-C
alphalist follows the record layouts read from Revenue Memorandum Circular No. 25-2024
Annex A. Version 7.3 widths were not in the Revenue Memorandum Circular No. 61-2024
PDF, so they are not in that layout. BIR Form 2316 item numbers follow the September
2021 ENCS. That PDF does not print coordinates, so page, x, and y stay null. Bank
advice is one generic CSV unless the caller supplies that bank's layout.
"""

from __future__ import annotations

import csv
import io
import json
import os
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from nexthrph.employer_choices import PRIOR_GROSS, PRIOR_TAXABLE
from nexthrph.money import ZERO, centavo, money, require_non_negative
from nexthrph.readings import reading_ids
from nexthrph.tax import resolve_prior_employer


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
	previous_employer_gross: object = None
	prior_employer_amount_basis: str = PRIOR_TAXABLE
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
				"previous_employer_taxable_compensation": _peso(row.previous_employer_compensation),
				"previous_employer_gross_compensation": _optional_peso(row.previous_employer_gross),
				"prior_employer_amount_basis": row.prior_employer_amount_basis,
				"previous_employer_amount_used": _peso(_previous_amount_used(row)),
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
			"# Column file. The positional .DAT is emit_alphalist_dat using the 1604-C record layouts read from RMC No. 25-2024 Annex A.",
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
		problem = _blocked_payment(index, row)
		if problem:
			blocked.append(problem)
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
	"previous_employer_taxable_compensation",
	"previous_employer_gross_compensation",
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


def _stated_amount(value: object) -> Decimal | None:
	if value is None or value == "":
		return None
	return money(value)


def _previous_employer_indicated(row: FilingRow) -> bool:
	"""True when the row names a previous employer or carries previous-employer pay.

	A blank gross is not an indication. Zero is not an indication. A negative
	amount is an indication, and ``_previous_amount_used`` rejects it.
	"""
	if str(row.previous_employer_tin or "").strip():
		return True
	if str(row.previous_employer_name or "").strip():
		return True
	for value in (
		row.previous_employer_compensation,
		row.previous_employer_tax_withheld,
		row.previous_employer_gross,
	):
		amount = _stated_amount(value)
		if amount is not None and amount != 0:
			return True
	return False


def _previous_amount_used(row: FilingRow) -> Decimal:
	"""Item 22. Zero when no previous employer is indicated.

	The basis is checked even when the amount is zero. On the gross basis, an
	indicated previous employer with an omitted gross still raises. An explicit
	zero is a real zero. A negative previous-employer amount is rejected.
	"""
	if row.prior_employer_amount_basis not in (PRIOR_TAXABLE, PRIOR_GROSS):
		raise ValueError(
			"prior_employer_amount_basis must be the 2316 taxable line or gross compensation."
		)
	for label, value in (
		("previous employer taxable compensation", row.previous_employer_compensation),
		("previous employer tax withheld", row.previous_employer_tax_withheld),
		("previous employer gross compensation", row.previous_employer_gross),
	):
		amount = _stated_amount(value)
		if amount is not None:
			require_non_negative(amount, label)
	if not _previous_employer_indicated(row):
		return ZERO
	return resolve_prior_employer(
		taxable_line=row.previous_employer_compensation,
		gross=row.previous_employer_gross,
		basis=row.prior_employer_amount_basis,
	)


def _schedule(row: FilingRow, year: int) -> str:
	if row.is_mwe:
		return "exempt_minimum_wage"
	if row.separated_on is not None and row.separated_on < date(year, 12, 31):
		return "terminated_before_31_december"
	gross = row.previous_employer_gross
	has_gross = gross not in (None, "") and money(gross) > 0
	if row.previous_employer_tin or money(row.previous_employer_compensation) > 0 or has_gross:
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
		"previous_employer_taxable_compensation": _peso(row.previous_employer_compensation),
		"previous_employer_gross_compensation": _optional_peso(row.previous_employer_gross),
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


def _optional_peso(value: object) -> str:
	"""Blank stays blank. An omitted previous-employer gross is not an explicit zero."""
	if value is None or value == "":
		return ""
	return _peso(value)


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


class LayoutIncomplete(ValueError):
	"""A versioned filing layout still needs the employer's annex or coordinates."""


def shipped_layout(filename: str) -> dict:
	path = os.path.join(os.path.dirname(__file__), "layouts", filename)
	with open(path, encoding="utf-8") as handle:
		return json.load(handle)


def emit_alphalist_dat(
	layout: dict,
	records: list[dict],
	*,
	schedule_numbers: dict[str, str] | None = None,
) -> str:
	"""Fixed-width DAT from a layout whose widths were read from an annex.

	The shipped 1604-C layout is Revenue Memorandum Circular No. 25-2024 Annex A.
	Each input row names a record type (``header``, ``schedule_1_detail``,
	``schedule_1_control``, ``schedule_2_detail``, or ``schedule_2_control``).
	Shaded codes such as D1 and 1604C are literals on that layout.

	Revenue Memorandum Circular No. 61-2024 (13 May 2024) says module version 7.3
	revised the file structures. That circular's PDF does not include the annex
	or any width, so this function does not invent a 7.3 line.

	A caller-supplied layout may still pass a flat ``fields`` list. That path
	writes one line shape and still needs ``schedule_numbers`` when a field
	source is ``schedule_num``.
	"""
	if layout.get("records"):
		return _emit_annex_records(layout, records)
	if schedule_numbers is None:
		raise LayoutIncomplete(
			"A flat alphalist layout needs schedule_numbers. "
			"The annex assigns the schedule numbers."
		)
	problems = []
	if not layout.get("issuance_ref"):
		problems.append("issuance_ref")
	for item in layout.get("fields") or []:
		if not item.get("width"):
			problems.append(item.get("name") or "field")
	if problems:
		raise LayoutIncomplete(
			"The alphalist layout is not ready to emit a DAT. "
			"issuance_ref and every field width have to be read from the annex. "
			"Missing: " + ", ".join(problems)
		)
	newline = layout.get("newline", "\r\n")
	lines = []
	for record in records:
		schedule_id = record.get("schedule_id")
		number = schedule_numbers.get(schedule_id or "")
		if not number:
			raise LayoutIncomplete(
				f"No schedule number is pasted for {schedule_id}. "
				"The annex assigns the schedule numbers; this package does not."
			)
		parts = []
		for item in layout["fields"]:
			if item.get("source") == "schedule_num":
				value = number
			else:
				value = record.get(item["source"])
			parts.append(_fit_layout_field(value, item))
		lines.append("".join(parts))
	return newline.join(lines) + newline


def _emit_annex_records(layout: dict, records: list[dict]) -> str:
	"""One fixed-width line per row, using the record type named on the row."""
	if not layout.get("issuance_ref"):
		raise LayoutIncomplete(
			"The alphalist layout has no issuance_ref. "
			"A width is loaded only from the annex that was read."
		)
	defined = layout.get("records") or {}
	problems = []
	for record_name, fields in defined.items():
		for item in fields:
			if not item.get("width"):
				problems.append(f"{record_name}.{item.get('name') or 'field'}")
	if problems:
		raise LayoutIncomplete(
			"The alphalist layout has a blank width. "
			"Missing: " + ", ".join(problems)
		)
	newline = layout.get("newline", "\r\n")
	lines = []
	for record in records:
		record_name = record.get("record")
		fields = defined.get(record_name or "")
		if not fields:
			raise LayoutIncomplete(
				f"No annex record is named {record_name}. "
				"Use header, schedule_1_detail, schedule_1_control, "
				"schedule_2_detail, or schedule_2_control."
			)
		parts = []
		for item in fields:
			if "literal" in item:
				value = item["literal"]
			else:
				value = record.get(item.get("source") or item["name"])
			parts.append(_fit_layout_field(value, item))
		lines.append("".join(parts))
	return newline.join(lines) + newline


def alphalist_filename(layout: dict, *, tin: str, branch_code: str, return_period: str) -> str:
	"""File name from Annex B of Revenue Memorandum Circular No. 25-2024.

	The shipped layout sets ``file_name_confirmed`` because that annex was read.
	A caller-supplied layout still has to set the flag. The return-period token
	on the annex is eight characters, MMDDYYYY. This function does not rewrite
	the return period it is given.

	``{tin9}`` and ``{branch4}`` are the nine-digit TIN and the four-digit branch
	code. Punctuation is removed and a short value is padded with leading zeros.
	"""
	if not layout.get("file_name_confirmed"):
		raise LayoutIncomplete(
			"The alphalist file-name pattern is not confirmed. "
			"Set file_name_confirmed after checking Annex B of the module version you will submit."
		)
	pattern = layout.get("file_name_pattern") or "{tin9}{branch4}{return_period}1604C.DAT"
	return pattern.format(
		tin9=_fixed_width_digits(tin, 9, "TIN"),
		branch4=_fixed_width_digits(branch_code, 4, "branch code"),
		return_period=return_period,
	)


def _fixed_width_digits(value: str, width: int, label: str) -> str:
	digits = "".join(character for character in str(value) if character.isdigit())
	if not digits:
		raise ValueError(f"{label} needs digits. Punctuation is removed before the file name is built.")
	if len(digits) > width:
		raise ValueError(
			f"{label} has {len(digits)} digits after punctuation is removed. The file name keeps {width}."
		)
	return digits.zfill(width)


def map_form_2316(data: dict, layout: dict | None = None) -> list[dict]:
	"""Item values for BIR Form 2316. Coordinates are copied from the layout and may be null."""
	if layout is None:
		layout = shipped_layout("bir_form_2316.json")
	compiled = _compile_2316(data)
	mapped = []
	for item in layout["items"]:
		mapped.append(
			{
				"item": item["item"],
				"label": item["label"],
				"source": item["source"],
				"value": compiled.get(item["source"]),
				"page": item.get("page"),
				"x": item.get("x"),
				"y": item.get("y"),
			}
		)
	return mapped


def require_2316_coordinates(layout: dict | None = None) -> None:
	"""Refuse to treat the item map as a print overlay while coordinates are blank.

	The shipped map is BIR Form No. 2316 September 2021 (ENCS). That PDF has no
	AcroForm rectangles and does not print page, x, or y, so those values stay
	null. Revenue Memorandum Circular No. 100-2019 circularized the earlier
	January 2018 ENCS. A coordinate that was not on the form is not filled in.
	"""
	if layout is None:
		layout = shipped_layout("bir_form_2316.json")
	missing = [
		item["item"]
		for item in layout["items"]
		if item.get("page") is None or item.get("x") is None or item.get("y") is None
	]
	if missing:
		raise LayoutIncomplete(
			"2316 print coordinates are blank. The September 2021 ENCS PDF does not "
			"print page, x, or y, and it has no AcroForm rectangles. "
			"Item numbers follow that form. No coordinate was guessed."
		)


def render_bank_layout(
	bank_name: str,
	rows: list[FilingRow],
	layout: dict | None = None,
	*,
	batch_reference: str,
) -> GeneratedFile:
	"""A bank's own file, only when the caller passes that bank's layout.

	``bank_advice`` remains the generic CSV. This function does not contain a
	BDO, BPI, UnionBank, or Metrobank format.
	"""
	if layout is None:
		raise LayoutIncomplete(
			f"No file layout is shipped for {bank_name}. "
			"bank_advice writes one generic CSV with bank name, account number, "
			"account name, net pay, and a reference. Pass the bank's current "
			"specification as layout before emitting that bank's file."
		)
	if layout.get("bank_name") != bank_name:
		raise ValueError("The layout bank_name does not match the bank being rendered.")
	columns = list(layout.get("columns") or [])
	if not columns:
		raise LayoutIncomplete("The bank layout needs the column names from that bank's specification.")
	detail = []
	blocked = []
	for index, row in enumerate(rows, start=1):
		problem = _blocked_payment(index, row, require_bank_name="bank_name" in columns)
		if problem:
			blocked.append(problem)
			continue
		source = {
			"employee_name": row.employee_name,
			"bank_name": row.bank_name,
			"account_number": row.account_number,
			"account_name": row.account_name or row.employee_name,
			"net_pay": _peso(row.net_pay),
			"amount": _peso(row.net_pay),
			"reference": row.reference or batch_reference,
		}
		detail.append({column: source.get(column, "") for column in columns})
	header = [f"# {bank_name} file from the caller-supplied layout. Batch {batch_reference}"]
	return GeneratedFile(
		title=bank_name,
		text=_csv(header, columns, detail),
		rows=detail,
		trailer={"count": str(len(detail))},
		tie_out_ok=not blocked,
		differences=tuple(blocked),
		readings=(),
		blocked=tuple(blocked),
	)


def _blocked_payment(index: int, row: FilingRow, *, require_bank_name: bool = True) -> str | None:
	"""Account number, account name, and a non-negative net pay.

	The generic advice always needs the row's bank name. A named bank file
	needs it only when that layout writes the bank_name column. The destination
	bank is the argument to ``render_bank_layout``.
	"""
	account_name = row.account_name or row.employee_name
	problems = []
	if require_bank_name and not row.bank_name:
		problems.append("bank name")
	if not row.account_number:
		problems.append("account number")
	if not account_name:
		problems.append("account name")
	if money(row.net_pay) < 0:
		problems.append("negative net pay")
	if not problems:
		return None
	return f"Row {index} {row.employee_name}: missing or unusable {', '.join(problems)}."


_2316_NONTAX = (
	"nontax_basic",
	"nontax_holiday_mwe",
	"nontax_ot_mwe",
	"nontax_nd_mwe",
	"nontax_hazard_mwe",
	"nontax_thirteenth",
	"nontax_de_minimis",
	"nontax_statutory",
	"nontax_other",
)
_2316_TAXABLE = (
	"tax_basic",
	"tax_representation",
	"tax_transportation",
	"tax_cola",
	"tax_housing",
	"tax_other_regular_a",
	"tax_other_regular_b",
	"tax_commission",
	"tax_profit_sharing",
	"tax_fees",
	"tax_thirteenth",
	"tax_hazard",
	"tax_overtime",
	"tax_other_supplementary_a",
	"tax_other_supplementary_b",
)


def _compile_2316(data: dict) -> dict:
	values = dict(data)
	has_previous = bool(data.get("has_previous_employer"))
	basis = data.get("prior_employer_amount_basis", PRIOR_TAXABLE)
	taxable_line = data.get("previous_employer_taxable", data.get("previous_employer_compensation"))
	gross = data.get("previous_employer_gross")
	if has_previous:
		values["previous_taxable_used"] = resolve_prior_employer(
			taxable_line=taxable_line,
			gross=gross,
			basis=basis,
		)
	else:
		values["previous_taxable_used"] = ZERO
	if all(data.get(key) is not None for key in _2316_NONTAX):
		values["present_nontaxable_total"] = centavo(sum((money(data[key]) for key in _2316_NONTAX), ZERO))
	if all(data.get(key) is not None for key in _2316_TAXABLE):
		values["present_taxable_total"] = centavo(sum((money(data[key]) for key in _2316_TAXABLE), ZERO))
	nontax_total = values.get("present_nontaxable_total")
	tax_total = values.get("present_taxable_total")
	if nontax_total is not None and tax_total is not None:
		values["present_gross"] = centavo(nontax_total + tax_total)
		values["present_taxable_compensation"] = tax_total
		values["gross_taxable_compensation"] = centavo(tax_total + values["previous_taxable_used"])
	present_withheld = data.get("tax_withheld_present")
	previous_withheld = data.get("tax_withheld_previous")
	if not has_previous and previous_withheld is None:
		previous_withheld = 0
		values["tax_withheld_previous"] = ZERO
	if present_withheld is not None and previous_withheld is not None:
		values["tax_withheld_adjusted"] = centavo(money(present_withheld) + money(previous_withheld))
	pera = data.get("pera_tax_credit")
	adjusted = values.get("tax_withheld_adjusted")
	if adjusted is not None and pera is not None:
		# Item 28 on the September 2021 ENCS is the sum of items 26 and 27.
		values["total_taxes_withheld"] = centavo(money(adjusted) + money(pera))
	return values


def _fit_layout_field(value: object, item: dict) -> str:
	width = int(item["width"])
	required = item.get("required", True)
	if value is None or value == "":
		if required:
			raise LayoutIncomplete(f"{item['name']} is required and has no value.")
		return " " * width
	kind = item.get("kind", "text")
	if kind == "money":
		picture = item.get("format")
		if picture not in ("decimal-2", "9(11).99", "9(11).00"):
			raise LayoutIncomplete(
				f"{item['name']} needs a two-decimal picture before it can be written. "
				"The annex pictures read so far are 9(11).99 and 9(11).00."
			)
		quantized = money(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
		text = f"{quantized:.2f}"
		fitted = text.rjust(width)
	elif kind == "number":
		text = str(value).replace("\n", " ").replace("\r", " ")
		fitted = text.rjust(width)
	else:
		text = str(value).replace("\n", " ").replace("\r", " ")
		fitted = text.ljust(width)
	if len(fitted) > width:
		raise ValueError(f"{item['name']} does not fit in width {width}.")
	return fitted
