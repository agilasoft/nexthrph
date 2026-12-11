"""Tax base, annual brackets, and the daily, weekly, semi-monthly, and monthly tables.

Brackets and frequency rows are the rows the employer transcribed. This module
does not ship a BIR peso grid. Slab-plus-true-up does not also apply a frequency
table. Go-live still runs the tax-agent sign-off control.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from nexthrph.employer_choices import (
	PRIOR_GROSS,
	PRIOR_TAXABLE,
	TaxAgentSignoff,
	TaxAgentSignoffMissing,
	require_tax_agent_signoff,
)
from nexthrph.money import centavo, money, require_non_negative
from nexthrph.readings import reading_ids
from nexthrph.thirteenth import EarningLine

FREQUENCIES = ("Daily", "Weekly", "Semi-monthly", "Monthly")

STATUTORY_EMPLOYEE = frozenset({"SSS_EE", "SSS_MPF_EE", "PHIC_EE", "HDMF_EE"})


@dataclass(frozen=True)
class Bracket:
	from_amount: object
	to_amount: object
	percent: object


@dataclass(frozen=True)
class TaxBase:
	taxable_earnings: Decimal
	statutory_employee: Decimal
	adjusted_base: Decimal
	non_taxable_earnings: Decimal
	note: str


@dataclass(frozen=True)
class Annualization:
	annual_taxable_compensation: Decimal
	annual_tax: Decimal
	tax_already_withheld: Decimal
	remaining_tax: Decimal
	readings: tuple[str, ...]
	note: str

	def withholding_delta(self, frappe_wht_on_this_draft: object) -> Decimal:
		"""Difference to book on this draft. Do not add ``remaining_tax`` on top of a WHT line that is already the Frappe figure."""
		return centavo(self.remaining_tax - money(frappe_wht_on_this_draft))


def adjust_tax_base(lines: list[EarningLine]) -> TaxBase:
	"""Taxable earnings minus employee SSS, PhilHealth, and Pag-IBIG.

	A line is an earning when it is not one of the statutory deduction
	abbreviations. ``tax_applicable`` false keeps it out of the base.
	Pass deduction lines for the four statutory abbreviations.
	"""
	taxable = Decimal(0)
	non_taxable = Decimal(0)
	statutory = Decimal(0)
	for line in lines:
		amount = money(line.amount)
		if line.abbreviation in STATUTORY_EMPLOYEE:
			statutory += amount
			continue
		if line.tax_applicable:
			taxable += amount
		else:
			non_taxable += amount
	taxable = require_non_negative(taxable, "taxable earnings")
	statutory = require_non_negative(statutory, "statutory employee shares")
	adjusted = taxable - statutory
	note = "Adjusted base is taxable earnings minus employee SSS, PhilHealth, and Pag-IBIG."
	if adjusted < 0:
		adjusted = Decimal(0)
		note = "Employee statutory shares exceed taxable earnings. The adjusted base is zero."
	return TaxBase(
		taxable_earnings=centavo(taxable),
		statutory_employee=centavo(statutory),
		adjusted_base=centavo(adjusted),
		non_taxable_earnings=centavo(non_taxable),
		note=note,
	)


def graduated_tax(income: object, brackets: list[Bracket]) -> Decimal:
	"""Marginal tax. The first row is the zero-rate band. No separate exemption is subtracted."""
	if not brackets:
		raise ValueError(
			"Official table missing: PH Withholding Table has no brackets. "
			"Transcribe the BIR table before annualizing. This function does not ship the grid."
		)
	amount = require_non_negative(money(income), "income")
	ordered = sorted(brackets, key=lambda row: money(row.from_amount))
	tax = Decimal(0)
	for row in ordered:
		start = money(row.from_amount)
		if amount <= start:
			continue
		end = amount if _open_ceiling(row.to_amount) else money(row.to_amount)
		slice_amount = min(amount, end) - start
		if slice_amount <= 0:
			continue
		tax += slice_amount * money(row.percent) / Decimal(100)
	return centavo(tax)


def december_annualization(
	*,
	taxable_earnings: object,
	employee_statutory: object,
	brackets: list[Bracket],
	de_minimis_within_ceiling: object = 0,
	basket_non_taxable: object = 0,
	earnings_are_taxable_components: bool = True,
	previous_employer_compensation: object = 0,
	previous_employer_gross: object = None,
	prior_employer_amount_basis: str = PRIOR_TAXABLE,
	previous_employer_tax_withheld: object = 0,
	tax_withheld_on_submitted_slips: object = 0,
) -> Annualization:
	"""Annual tax minus tax already withheld on submitted slips and on a prior 2316.

	``remaining_tax`` is what the December or separation slip still withholds.
	A negative figure is a refund. It replaces this draft's Frappe WHT; use
	``withholding_delta`` when that draft already has a WHT line.
	"""
	taxable = require_non_negative(money(taxable_earnings), "taxable_earnings")
	statutory = require_non_negative(money(employee_statutory), "employee_statutory")
	de_minimis = require_non_negative(money(de_minimis_within_ceiling), "de_minimis_within_ceiling")
	basket = require_non_negative(money(basket_non_taxable), "basket_non_taxable")
	previous = resolve_prior_employer(
		taxable_line=previous_employer_compensation,
		gross=previous_employer_gross,
		basis=prior_employer_amount_basis,
	)
	previous_tax = require_non_negative(money(previous_employer_tax_withheld), "previous_employer_tax_withheld")
	withheld = require_non_negative(money(tax_withheld_on_submitted_slips), "tax_withheld_on_submitted_slips")

	if earnings_are_taxable_components:
		annual = taxable - statutory + previous
		note = (
			"Tax-applicable earnings already exclude de minimis and 13th-month pay inside the basket, "
			"so those amounts are not subtracted again."
		)
	else:
		annual = taxable - statutory - de_minimis - basket + previous
		note = "Started from gross compensation and subtracted statutory contributions, de minimis, and the non-taxable basket."
	if prior_employer_amount_basis == PRIOR_GROSS:
		note += " Previous-employer pay is the gross amount."
	else:
		note += " Previous-employer pay is the 2316 taxable line."
	if annual < 0:
		annual = Decimal(0)
	annual_tax = graduated_tax(annual, brackets)
	remaining = centavo(annual_tax - withheld - previous_tax)
	return Annualization(
		annual_taxable_compensation=centavo(annual),
		annual_tax=annual_tax,
		tax_already_withheld=centavo(withheld + previous_tax),
		remaining_tax=remaining,
		readings=reading_ids("TAX_BASE_NO_DOUBLE_SUBTRACT", "PREVIOUS_EMPLOYER_LINE"),
		note=note + " The daily, weekly, semi-monthly, and monthly BIR tables are not applied.",
	)


def resolve_prior_employer(*, taxable_line: object, gross: object, basis: str = PRIOR_TAXABLE) -> Decimal:
	"""Amount of previous-employer pay that enters annualization and 2316 item 22.

	The default basis is the 2316 taxable line. Gross is used only when ``basis``
	says so. A blank selected field raises. The other field is left unused.
	"""
	if basis == PRIOR_TAXABLE:
		if taxable_line is None:
			raise ValueError(
				"The 2316 taxable line is blank, so there is no previous-employer amount to add. "
				"Fill that line, or set prior_employer_amount_basis to gross compensation and fill the gross field."
			)
		return require_non_negative(money(taxable_line), "previous employer taxable compensation")
	if basis == PRIOR_GROSS:
		if gross is None:
			raise ValueError(
				"Gross previous-employer compensation is blank. "
				"Fill it before annualizing on the gross basis."
			)
		return require_non_negative(money(gross), "previous employer gross compensation")
	raise ValueError(
		"prior_employer_amount_basis must be the 2316 taxable line or gross compensation."
	)


def frequency_withholding(compensation: object, rows: list, *, frequency: str) -> Decimal:
	"""Tax from one pasted frequency-table row: fixed tax plus a percent of the excess.

	``frequency`` is Daily, Weekly, Semi-monthly, or Monthly. An empty row list raises.
	The percent is in percent points. ``excess_over`` is the amount copied from the
	BIR row. This does not walk the annual brackets.
	"""
	if frequency not in FREQUENCIES:
		raise ValueError("Frequency must be Daily, Weekly, Semi-monthly, or Monthly.")
	if not rows:
		raise ValueError(
			f"Official table missing: the {frequency} withholding table has no rows. "
			"Paste it from bir.gov.ph. This function does not ship the grid."
		)
	amount = require_non_negative(money(compensation), "compensation")
	matches = [row for row in rows if _frequency_contains(row, amount)]
	if len(matches) != 1:
		raise ValueError(
			f"{frequency} compensation {amount} matched {len(matches)} rows. "
			"The transcribed table needs one range per compensation amount."
		)
	row = matches[0]
	fixed = money(_field(row, "fixed_tax"))
	percent = money(_field(row, "percent_of_excess"))
	excess_over = money(_field(row, "excess_over"))
	tax = fixed + percent / Decimal(100) * (amount - excess_over)
	if tax < 0:
		raise ValueError(
			"The pasted frequency row produced a negative tax. "
			"Check the fixed tax, the percent, and the excess-over amount."
		)
	return centavo(tax)


def compensation_tax(
	*,
	method: str,
	taxable_income: object,
	brackets: list | None = None,
	frequency_rows: list | None = None,
	frequency: str | None = None,
) -> Decimal:
	"""One withholding method. The annual brackets and a frequency table are not stacked."""
	if method == "Slab plus true-up":
		if frequency_rows:
			raise ValueError(
				"Slab plus true-up does not also apply a frequency withholding table."
			)
		return graduated_tax(taxable_income, brackets or [])
	if method == "Frequency table":
		if not frequency:
			raise ValueError("Name the frequency: Daily, Weekly, Semi-monthly, or Monthly.")
		return frequency_withholding(taxable_income, frequency_rows or [], frequency=frequency)
	raise ValueError("Withholding method must be Slab plus true-up or Frequency table.")


def go_live_withholding(
	signoff: TaxAgentSignoff,
	*,
	method: str,
	taxable_income: object,
	brackets: list | None = None,
	frequency_rows: list | None = None,
	frequency: str | None = None,
) -> Decimal:
	"""Withholding after the tax-agent sign-off control.

	The control checks that a name, a date, and an acceptance were entered for
	the same method. It does not decide whether that method is lawful.
	"""
	require_tax_agent_signoff(signoff)
	if method != signoff.method:
		raise TaxAgentSignoffMissing(
			"The sign-off names a different withholding method than the one being calculated."
		)
	return compensation_tax(
		method=method,
		taxable_income=taxable_income,
		brackets=brackets,
		frequency_rows=frequency_rows,
		frequency=frequency,
	)


def _open_ceiling(value: object) -> bool:
	"""A blank ceiling, including a Currency field stored as 0, has no upper bound."""
	return value is None or value == "" or money(value) == 0


def _field(row: object, name: str) -> object:
	if isinstance(row, dict):
		if name not in row or row[name] is None:
			raise ValueError(
				f"Official table missing: the frequency row has no {name}. "
				"Copy that figure from the BIR table."
			)
		return row[name]
	value = getattr(row, name, None)
	if value is None:
		raise ValueError(
			f"Official table missing: the frequency row has no {name}. "
			"Copy that figure from the BIR table."
		)
	return value


def _frequency_contains(row: object, compensation: Decimal) -> bool:
	start = money(_field(row, "compensation_from"))
	if compensation < start:
		return False
	if isinstance(row, dict):
		end = row.get("compensation_to")
	else:
		end = getattr(row, "compensation_to", None)
	# A blank Currency field is stored as 0. That 0 is an open ceiling, not a band that ends at zero.
	if _open_ceiling(end):
		return True
	return compensation <= money(end)
