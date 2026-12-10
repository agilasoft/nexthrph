"""Tax base net of employee statutory contributions, and December or separation annualization.

Brackets are the rows the employer transcribed into PH Withholding Table.
This module does not ship a BIR peso grid and does not reproduce the daily,
weekly, semi-monthly, or monthly withholding table. Those frequency tables
remain a separate centavo-match, and O12 still requires the tax agent's acceptance.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from nexthrph.money import ZERO, centavo, money, require_non_negative
from nexthrph.readings import reading_ids
from nexthrph.thirteenth import EarningLine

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
		end = amount if row.to_amount is None else money(row.to_amount)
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
	previous = require_non_negative(money(previous_employer_compensation), "previous_employer_compensation")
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
