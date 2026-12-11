"""Calculators that used to raise NotImplementedError.

Import the names from here or from the modules that implement them. Empty SSS
and withholding registers still raise, because a missing official table is not
a zero and not a percent of basic.
"""

from __future__ import annotations

from nexthrph.contributions import pagibig_premium, philhealth_premium
from nexthrph.de_minimis import split_de_minimis
from nexthrph.employer_choices import require_tax_agent_signoff
from nexthrph.net_pay import cap_negative_net_pay
from nexthrph.premium import night_hours_from_intervals, price_dole_premium_matrix
from nexthrph.separation import retirement_pay, separation_pay
from nexthrph.sil import accrued_service_incentive_leave
from nexthrph.sss_lookup import lookup_sss_shares, sss_shares_for_cutoff
from nexthrph.tax import adjust_tax_base, december_annualization, frequency_withholding, go_live_withholding
from nexthrph.thirteenth import thirteenth_month_pay

__all__ = [
	"accrued_service_incentive_leave",
	"adjust_tax_base",
	"cap_negative_net_pay",
	"december_annualization",
	"frequency_withholding",
	"go_live_withholding",
	"lookup_sss_shares",
	"night_hours_from_intervals",
	"pagibig_premium",
	"philhealth_premium",
	"price_dole_premium_matrix",
	"require_tax_agent_signoff",
	"retirement_pay",
	"separation_pay",
	"split_de_minimis",
	"sss_shares_for_cutoff",
	"thirteenth_month_pay",
]
