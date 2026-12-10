"""Explicit gaps. These functions refuse to calculate amounts.

Standard Frappe HR cannot price the DOLE premium matrix or Articles 298, 299,
and 302. Calling a stub raises NotImplementedError. No peso amount is returned.
"""

from __future__ import annotations


_PREMIUM = (
	"DOLE premium-matrix pricing is not calculated here. "
	"Overtime Type has one standard multiplier and cannot express regular-holiday, "
	"special-day, and rest-day combinations, or night differential stacked on them. "
	"Book the payroll officer's extra-only amount as Additional Salary on the "
	"premium components, or replace this stub with tested custom code."
)

_SEPARATION = (
	"Articles 298 and 299 separation pay, and the RA 7641 22.5-day retirement "
	"pay formula, are not calculated here. Full and Final Statement only settles "
	"documents that already have amounts. Enter SEP_PAY, SEP_TX, or RET_PAY as "
	"Additional Salary. Do not treat an untested Gratuity Rule as RA 7641."
)

_SSS = (
	"SSS employee, employer, EC, and MPF shares are a monthly-salary-credit "
	"lookup. Paste the official schedule into PH SSS Contribution Schedule. "
	"This function does not compute a share and does not ship a peso grid."
)

_THIRTEENTH = (
	"13th-month pay is one-twelfth of basic earned on submitted slips for the "
	"calendar year. Standard Frappe has no cross-slip computation. Enter TH13 "
	"and TH13_TX as Additional Salary. A monthly formula of base divided by 12 "
	"that also pays cash will overpay."
)

_TAX_BASE = (
	"Employee SSS, PhilHealth, and Pag-IBIG contributions reduce taxable "
	"compensation. This package does not adjust Frappe's tax base. Go-live "
	"needs custom code or a documented manual true-up before submit."
)


def price_dole_premium_matrix(*_args: object, **_kwargs: object) -> None:
	raise NotImplementedError(_PREMIUM)


def separation_pay(*_args: object, **_kwargs: object) -> None:
	raise NotImplementedError(_SEPARATION)


def retirement_pay(*_args: object, **_kwargs: object) -> None:
	raise NotImplementedError(_SEPARATION)


def lookup_sss_shares(*_args: object, **_kwargs: object) -> None:
	raise NotImplementedError(_SSS)


def thirteenth_month_pay(*_args: object, **_kwargs: object) -> None:
	raise NotImplementedError(_THIRTEENTH)


def adjust_tax_base(*_args: object, **_kwargs: object) -> None:
	raise NotImplementedError(_TAX_BASE)
