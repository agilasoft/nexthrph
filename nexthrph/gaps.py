"""Calculators that used to raise NotImplementedError.

Import the names from here or from the modules that implement them. Empty SSS
and withholding registers still raise, because a missing official table is not
a zero and not a percent of basic.
"""

from __future__ import annotations

from nexthrph.net_pay import cap_negative_net_pay
from nexthrph.premium import night_hours_from_intervals, price_dole_premium_matrix
from nexthrph.separation import retirement_pay, separation_pay
from nexthrph.sss_lookup import lookup_sss_shares, sss_shares_for_cutoff
from nexthrph.tax import adjust_tax_base, december_annualization
from nexthrph.thirteenth import thirteenth_month_pay

__all__ = [
	"adjust_tax_base",
	"cap_negative_net_pay",
	"december_annualization",
	"lookup_sss_shares",
	"night_hours_from_intervals",
	"price_dole_premium_matrix",
	"retirement_pay",
	"separation_pay",
	"sss_shares_for_cutoff",
	"thirteenth_month_pay",
]
