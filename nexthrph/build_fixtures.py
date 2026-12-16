"""Write the JSON fixtures committed under nexthrph/fixtures and nexthrph/data.

Run from the repository root:

    python -m nexthrph.build_fixtures

SSS rows, PhilHealth and Pag-IBIG policy fields, BIR brackets, the frequency
tables other than daily, the exclusion basket, and the de minimis ceilings are
the figures in nexthrph.official_tables. The daily withholding grid, alphalist
widths, and 2316 coordinates are not.
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta

from nexthrph.employer_choices import company_choice_field_specs
from nexthrph.official_tables import (
	COMPANY_DEFAULTS,
	frequency_tables,
	sss_schedule,
	withholding_table,
)
from nexthrph.payroll_amounts import basic_pay_formula

APP_ROOT = os.path.dirname(__file__)
FIXTURES = os.path.join(APP_ROOT, "fixtures")
DATA = os.path.join(APP_ROOT, "data")

PREMIUM_GAP = (
	"No Salary Component formula. Payroll submit calls "
	"nexthrph.premium.price_dole_premium_matrix for the attendance in the period "
	"and writes the amount on the slip. "
	"Overtime hours are not inside monthly basic, so the default pays the full "
	"statutory multiple. overtime_hours_in_basic pays only the extra slice when "
	"basic already contained those hours."
)

SEP_GAP = (
	"nexthrph.separation.separation_pay computes Articles 298 and 299. "
	"Payroll submit writes SEP_PAY or SEP_TX on final pay when the separation ground is set. "
	"A blank ground does not invent an amount. A blank policy amount is not a company plan. "
	"Full and Final Statement still only settles the amount already entered."
)

RET_GAP = (
	"nexthrph.separation.retirement_pay computes daily basic rate times 22.5 "
	"times credited years. COLA is outside that rate. Payroll submit writes RET_PAY "
	"on final pay when the ground is Retirement. "
	"Do not use an untested Gratuity Rule in place of this formula."
)

SECOND_CUTOFF = (
	"Not on the bimonthly structure. Payroll submit writes the full monthly amount "
	"on the second cutoff only, from the whole month. The first cutoff does not deduct it."
)


def write_all(fixtures_dir: str = FIXTURES, data_dir: str = DATA) -> None:
	os.makedirs(fixtures_dir, exist_ok=True)
	os.makedirs(data_dir, exist_ok=True)
	for filename, builder in FIXTURE_BUILDERS:
		_dump(os.path.join(fixtures_dir, filename), builder())
	_dump(os.path.join(data_dir, "salary_structures.json"), salary_structures())


def _dump(path: str, payload: object) -> None:
	with open(path, "w", encoding="utf-8") as handle:
		json.dump(payload, handle, indent=2, ensure_ascii=False)
		handle.write("\n")


def _custom_field(dt: str, previous: str, spec: dict) -> tuple[dict, str]:
	fieldname = spec["fieldname"]
	row = {
		"doctype": "Custom Field",
		"name": f"{dt}-{fieldname}",
		"dt": dt,
		"module": "NextHR PH",
		"insert_after": previous,
	}
	row.update(spec)
	return row, fieldname


def _chain(dt: str, first_after: str, specs: list[dict]) -> list[dict]:
	rows = []
	previous = first_after
	for spec in specs:
		row, previous = _custom_field(dt, previous, spec)
		rows.append(row)
	return rows


def custom_fields() -> list[dict]:
	company = _chain(
		"Company",
		"tax_id",
		[
			{
				"fieldname": "ph_payroll_section",
				"fieldtype": "Section Break",
				"label": "Philippine Payroll",
			},
			{"fieldname": "sss_er_no", "fieldtype": "Data", "label": "SSS Employer Number"},
			{
				"fieldname": "philhealth_er_no",
				"fieldtype": "Data",
				"label": "PhilHealth Employer Number",
			},
			{
				"fieldname": "hdmf_er_no",
				"fieldtype": "Data",
				"label": "Pag-IBIG Employer Number",
			},
			{"fieldname": "bir_rdo", "fieldtype": "Data", "label": "BIR RDO"},
			{"fieldname": "ph_ref_column", "fieldtype": "Column Break", "label": "References"},
			{
				"fieldname": "sss_circular_ref",
				"fieldtype": "Data",
				"label": "SSS Circular Reference",
				"description": "SSS Circular No. 2024-006, dated 19 December 2024. The rows are on PH SSS Contribution Schedule, effective January 2025.",
			},
			{
				"fieldname": "philhealth_advisory_ref",
				"fieldtype": "Data",
				"label": "PhilHealth Advisory Reference",
				"description": "PhilHealth Advisory No. 2025-0002 states the 5 percent rate, the P10,000 floor, and the P100,000 ceiling for January 2025. Advisory No. 2026-0042, signed 21 July 2026, restates the 5 percent rate and illustrates those endpoints.",
			},
			{
				"fieldname": "hdmf_circular_ref",
				"fieldtype": "Data",
				"label": "Pag-IBIG Circular Reference",
				"description": "Pag-IBIG Fund Circular No. 460, dated 15 January 2024. DBM Circular Letter No. 2024-2 (1 February 2024) quotes its rate table and the maximum fund salary of P10,000.",
			},
			{
				"fieldname": "bir_wht_table_ref",
				"fieldtype": "Data",
				"label": "BIR Withholding Table Reference",
				"description": "RA No. 10963 section 24(A), schedule effective 1 January 2023, and RR No. 11-2018 Annex E. The daily Annex E rows are not loaded.",
			},
			{
				"fieldname": "ph_factor_section",
				"fieldtype": "Section Break",
				"label": "Factors and Basket",
			},
			{
				"fieldname": "eemr_factor",
				"fieldtype": "Int",
				"label": "EEMR Factor",
				"default": "365",
				"non_negative": 1,
				"description": "DOLE handbook guide for monthly-paid employees. Default 365. Refresh every January for the leap year and that year's proclamations.",
			},
			{
				"fieldname": "exclusion_basket_amount",
				"fieldtype": "Currency",
				"label": "13th Month and Other Benefits Exclusion Basket",
				"non_negative": 1,
				"description": "NIRC section 32(B)(7)(e) as amended by RA No. 10963: ninety thousand pesos. RMC No. 107-2024 (16 September 2024) restates that ceiling and cites RR No. 11-2018 (31 January 2018). RR No. 29-2025 did not change it.",
			},
			{
				"fieldname": "holiday_pay_covered",
				"fieldtype": "Check",
				"label": "Holiday Pay Covered",
				"default": "1",
				"description": "Package default: the establishment is covered. Clear this only when a small-establishment exclusion is confirmed.",
			},
			{
				"fieldname": "nd_covered",
				"fieldtype": "Check",
				"label": "Night Differential Covered",
				"default": "1",
				"description": "Package default: the establishment is covered. The night-differential small-establishment threshold is not more than five workers.",
			},
			{
				"fieldname": "sss_compensation_includes_ot",
				"fieldtype": "Check",
				"label": "SSS Compensation Includes Overtime",
				"default": "0",
				"description": "O14. Leave unchecked until the current SSS employer guide is on file. The MSC lookup reads this check. Unchecked means the compensation base is basic only.",
			},
			{
				"fieldname": "phic_section",
				"fieldtype": "Section Break",
				"label": "PhilHealth (T5)",
				"description": "Rate, floor, and ceiling from PhilHealth Advisory No. 2025-0002, restated by Advisory No. 2026-0042 (21 July 2026).",
			},
			{
				"fieldname": "phic_premium_rate",
				"fieldtype": "Percent",
				"label": "PhilHealth Premium Rate",
				"description": "5 percent of monthly basic salary. Advisory No. 2025-0002, and Advisory No. 2026-0042 signed 21 July 2026.",
			},
			{
				"fieldname": "phic_income_floor",
				"fieldtype": "Currency",
				"label": "PhilHealth Income Floor",
				"non_negative": 1,
				"description": "P10,000. Advisory No. 2025-0002. Advisory No. 2026-0042 illustrates P10,000 at a P500 premium.",
			},
			{
				"fieldname": "phic_income_ceiling",
				"fieldtype": "Currency",
				"label": "PhilHealth Income Ceiling",
				"non_negative": 1,
				"description": "P100,000. Advisory No. 2025-0002. Advisory No. 2026-0042 illustrates P100,000 at a P5,000 premium.",
			},
			{
				"fieldname": "phic_equal_sharing",
				"fieldtype": "Check",
				"label": "PhilHealth Premium Shared Equally",
				"default": "1",
				"description": "Package default remains equal sharing. Advisory No. 2025-0002 and Advisory No. 2026-0042 state the rate, floor, and ceiling and do not restate the sharing sentence. Check PhilHealth Circular No. 2020-0005 (Revision 1) before clearing this.",
			},
			{
				"fieldname": "hdmf_section",
				"fieldtype": "Section Break",
				"label": "Pag-IBIG (T6)",
				"description": "Pag-IBIG Fund Circular No. 460 (15 January 2024), as quoted by DBM Circular Letter No. 2024-2 (1 February 2024). The employer share is not deducted from the employee.",
			},
			{
				"fieldname": "hdmf_ee_rate_low",
				"fieldtype": "Percent",
				"label": "Pag-IBIG Employee Rate at or Below Threshold",
			},
			{
				"fieldname": "hdmf_ee_rate_high",
				"fieldtype": "Percent",
				"label": "Pag-IBIG Employee Rate Above Threshold",
			},
			{
				"fieldname": "hdmf_er_rate",
				"fieldtype": "Percent",
				"label": "Pag-IBIG Employer Rate",
				"description": "Employer rate. Not recovered from the employee.",
			},
			{
				"fieldname": "hdmf_fund_salary_threshold",
				"fieldtype": "Currency",
				"label": "Pag-IBIG Fund Salary Threshold",
				"non_negative": 1,
			},
			{
				"fieldname": "hdmf_max_fund_salary",
				"fieldtype": "Currency",
				"label": "Pag-IBIG Maximum Fund Salary",
				"non_negative": 1,
			},
			{
				"fieldname": "dm_section",
				"fieldtype": "Section Break",
				"label": "De Minimis Ceilings (T9)",
				"description": "RR No. 29-2025 (27 October 2025), section 2.78.1(A)(3). A blank ceiling is not zero.",
			},
			{
				"fieldname": "dm_monetized_vl_days",
				"fieldtype": "Float",
				"label": "De Minimis Monetized Vacation Leave (Days)",
				"non_negative": 1,
			},
			{
				"fieldname": "dm_government_monetized_leave",
				"fieldtype": "Currency",
				"label": "De Minimis Government Monetized Leave",
				"non_negative": 1,
				"description": "RR No. 29-2025 paragraph (b) names monetized vacation and sick leave paid to government officials and employees and states no ceiling. Leave blank when no ceiling applies. A number typed here is the employer's ceiling. Blank is not zero. No package default.",
			},
			{
				"fieldname": "dm_medical_dependents_monthly",
				"fieldtype": "Currency",
				"label": "De Minimis Medical Cash Allowance to Dependents",
				"non_negative": 1,
				"description": "RR No. 29-2025 states P333.00 per month or P2,000.00 per employee per semester. This default is the monthly ceiling. An employer who pays per semester replaces it with 2000 and applies that once a semester.",
			},
			{
				"fieldname": "dm_rice_monthly",
				"fieldtype": "Currency",
				"label": "De Minimis Rice Subsidy",
				"non_negative": 1,
			},
			{
				"fieldname": "dm_uniform_annual",
				"fieldtype": "Currency",
				"label": "De Minimis Uniform and Clothing Allowance",
				"non_negative": 1,
			},
			{
				"fieldname": "dm_medical_assistance_annual",
				"fieldtype": "Currency",
				"label": "De Minimis Medical Assistance",
				"non_negative": 1,
			},
			{
				"fieldname": "dm_laundry_monthly",
				"fieldtype": "Currency",
				"label": "De Minimis Laundry Allowance",
				"non_negative": 1,
			},
			{
				"fieldname": "dm_achievement_award_annual",
				"fieldtype": "Currency",
				"label": "De Minimis Achievement Award",
				"non_negative": 1,
				"description": "RR No. 29-2025: cash, a gift certificate, or tangible personal property, under a written plan that does not discriminate in favor of highly paid employees. Ceiling P12,000 a year.",
			},
			{
				"fieldname": "dm_gifts_annual",
				"fieldtype": "Currency",
				"label": "De Minimis Gifts",
				"non_negative": 1,
			},
			{
				"fieldname": "dm_ot_meal_percent_of_regional_minimum",
				"fieldtype": "Percent",
				"label": "De Minimis OT Meal Percent of Regional Minimum",
				"description": "RR No. 29-2025: 30 percent of the basic minimum wage on a per region basis. The peso ceiling for a day is this percent times Branch daily_minimum_basic. The wage amount stays blank until the wage order is copied.",
			},
			{
				"fieldname": "dm_cba_productivity_annual",
				"fieldtype": "Currency",
				"label": "De Minimis CBA and Productivity Incentive",
				"non_negative": 1,
				"description": "RR No. 29-2025: CBA and productivity incentive schemes combined, P12,000 per employee per taxable year.",
			},
		],
	)
	company.extend(_chain("Company", "dm_cba_productivity_annual", company_choice_field_specs()))
	branch = _chain(
		"Branch",
		"branch",
		[
			{
				"fieldname": "ph_wage_section",
				"fieldtype": "Section Break",
				"label": "Wage Order",
			},
			{
				"fieldname": "wage_region",
				"fieldtype": "Data",
				"label": "Wage Region",
				"description": "O3. No region is assumed.",
			},
			{"fieldname": "wage_order_no", "fieldtype": "Data", "label": "Wage Order Number"},
			{
				"fieldname": "wage_order_effectivity",
				"fieldtype": "Date",
				"label": "Wage Order Effectivity",
			},
			{
				"fieldname": "daily_minimum_basic",
				"fieldtype": "Currency",
				"label": "Daily Minimum Basic",
				"non_negative": 1,
				"description": "Copy from the current NWPC wage order. Blank until the region is named.",
			},
			{
				"fieldname": "daily_cola",
				"fieldtype": "Currency",
				"label": "Daily COLA",
				"non_negative": 1,
				"description": "Only a COLA the wage order states separately. Leave blank when the order integrated COLA or no order is on file.",
			},
			{
				"fieldname": "holiday_list_name",
				"fieldtype": "Data",
				"label": "Holiday List Name (Informational)",
				"description": "Informational only. The operative link is Holiday List Assignment.",
			},
		],
	)
	employee = _chain(
		"Employee",
		"date_of_joining",
		[
			{
				"fieldname": "ph_class_section",
				"fieldtype": "Section Break",
				"label": "Philippine Employment",
			},
			{
				"fieldname": "labor_standards_class",
				"fieldtype": "Select",
				"label": "Labor Standards Class",
				"options": "\nCovered\nManagerial\nManagerial staff\nField personnel\nOther exempt",
				"description": "Article 82 tests from the duties, not the job title. Blank until HR fills it in.",
			},
			{
				"fieldname": "pay_basis",
				"fieldtype": "Select",
				"label": "Pay Basis",
				"options": "\nMonthly-paid\nDaily-paid",
				"description": "Monthly-paid means the DOLE definition: paid for every calendar day, factor 365 on Structure A.",
			},
			{
				"fieldname": "is_mwe",
				"fieldtype": "Check",
				"label": "Minimum Wage Earner",
				"default": "0",
				"description": "O15. Leave unchecked until HR lists the employee against the wage order. Do not flag someone to save tax.",
			},
			{
				"fieldname": "rank_for_13th",
				"fieldtype": "Select",
				"label": "Rank for 13th Month",
				"options": "\nRank-and-file\nManagerial",
				"description": "Supervisory is not managerial. Mandatory 13th-month pay follows this field, not the job title.",
			},
			{
				"fieldname": "probation_end_date",
				"fieldtype": "Date",
				"label": "Probation End Date",
				"description": "Joining date plus six months, unless counsel has written a lawful longer period. The package does not auto-convert the employment type.",
			},
			{
				"fieldname": "regularization_review_date",
				"fieldtype": "Date",
				"label": "Casual Regularization Review Date",
				"description": "Joining date plus one year for a casual employee. HR changes the type; the system does not.",
			},
			{
				"fieldname": "project_or_season",
				"fieldtype": "Data",
				"label": "Project or Season",
			},
			{
				"fieldname": "separation_ground",
				"fieldtype": "Select",
				"label": "Separation Ground",
				"options": (
					"\nInstallation of labor-saving devices"
					"\nRedundancy"
					"\nImpossible reinstatement"
					"\nRetrenchment"
					"\nClosure or cessation"
					"\nDisease"
					"\nJust cause"
					"\nResignation"
					"\nEnd of project"
					"\nEnd of fixed term"
					"\nEnd of season"
					"\nRetirement"
					"\nDeath"
				),
				"description": "Filled at exit. separation_pay reads it and selects SEP_PAY or SEP_TX. Retirement uses retirement_pay instead.",
			},
			{
				"fieldname": "ph_gov_section",
				"fieldtype": "Section Break",
				"label": "Government Numbers",
			},
			{"fieldname": "tin", "fieldtype": "Data", "label": "TIN"},
			{"fieldname": "sss_no", "fieldtype": "Data", "label": "SSS Number"},
			{"fieldname": "philhealth_no", "fieldtype": "Data", "label": "PhilHealth Number"},
			{"fieldname": "hdmf_mid", "fieldtype": "Data", "label": "Pag-IBIG MID"},
			{
				"fieldname": "ph_prev_section",
				"fieldtype": "Section Break",
				"label": "Previous Employer and Substituted Filing",
			},
			{
				"fieldname": "substituted_filing",
				"fieldtype": "Check",
				"label": "Substituted Filing",
				"default": "0",
				"description": "Set at year-end from the current 2316 instructions. Not a formula.",
			},
			{
				"fieldname": "previous_employer_name",
				"fieldtype": "Data",
				"label": "Previous Employer Name",
			},
			{
				"fieldname": "previous_employer_tin",
				"fieldtype": "Data",
				"label": "Previous Employer TIN",
			},
			{
				"fieldname": "previous_employer_compensation",
				"fieldtype": "Currency",
				"label": "Previous Employer Taxable Compensation",
				"non_negative": 1,
				"description": "The taxable compensation line on BIR Form 2316. Annualization and item 22 use this amount while prior_employer_amount_basis is the package default. Blank until that form is on file.",
			},
			{
				"fieldname": "previous_employer_gross_compensation",
				"fieldtype": "Currency",
				"label": "Previous Employer Gross Compensation",
				"non_negative": 1,
				"description": "Gross compensation from the previous employer. Used for annualization and item 22 only when prior_employer_amount_basis is Gross compensation.",
			},
			{
				"fieldname": "previous_employer_tax_withheld",
				"fieldtype": "Currency",
				"label": "Previous Employer Tax Withheld",
				"non_negative": 1,
			},
			{
				"fieldname": "ph_bank_section",
				"fieldtype": "Section Break",
				"label": "Bank Advice",
			},
			{
				"fieldname": "ph_bank_name",
				"fieldtype": "Data",
				"label": "Bank Name",
				"description": "Printed on the generic bank advice. A bank's own file layout is a separate specification.",
			},
			{
				"fieldname": "ph_bank_account_no",
				"fieldtype": "Data",
				"label": "Bank Account Number",
			},
			{
				"fieldname": "ph_bank_account_name",
				"fieldtype": "Data",
				"label": "Bank Account Name",
				"description": "Must match the payee on the generic bank advice.",
			},
		],
	)
	holiday = _chain(
		"Holiday",
		"description",
		[
			{
				"fieldname": "holiday_class",
				"fieldtype": "Select",
				"label": "Holiday Class",
				"options": "\nRegular\nSpecial Non-Working\nRegional",
				"description": "Does not price the day. Special working days must not be rows on the Holiday List.",
			}
		],
	)
	holiday_list = _chain(
		"Holiday List",
		"holiday_list_name",
		[
			{
				"fieldname": "proclamation_ref",
				"fieldtype": "Data",
				"label": "Proclamation Reference",
				"description": "Official Gazette proclamation used for this list. Blank until it is loaded.",
			},
			{
				"fieldname": "list_complete",
				"fieldtype": "Check",
				"label": "Proclamation Loaded",
				"default": "0",
				"description": "Check only after movable regular holidays and proclaimed special non-working days are added. The fixed-date seed is not a complete list. Do not assign it until this is checked.",
			},
		],
	)
	payroll_period = _chain(
		"Payroll Period",
		"end_date",
		[
			{
				"fieldname": "exclusion_basket_amount",
				"fieldtype": "Currency",
				"label": "13th Month and Other Benefits Exclusion Basket",
				"non_negative": 1,
				"description": "Same figure as Company exclusion_basket_amount. NIRC section 32(B)(7)(e) as amended by RA No. 10963, restated by RMC No. 107-2024 (16 September 2024): ninety thousand pesos.",
			}
		],
	)
	shift = _chain(
		"Shift Type",
		"end_time",
		[
			{
				"fieldname": "unpaid_meal",
				"fieldtype": "Data",
				"label": "Unpaid Meal",
				"description": "Meal is not hours worked. The ordinary day shift uses 12:00-13:00. A night shift must name its own meal. Coffee breaks of five to twenty minutes are hours worked and are not this field.",
			}
		],
	)
	payroll_entry = _chain(
		"Payroll Entry",
		"end_date",
		[
			{
				"fieldname": "advisory_check",
				"fieldtype": "Link",
				"label": "Statutory Advisory Check",
				"options": "Statutory Advisory Check",
				"description": (
					"Approved Monthly run for this payroll month. The first Payroll Entry "
					"of the month is not submitted while the link is empty or the run is "
					"still Draft, In review, or Change pending."
				),
			},
			{
				"fieldname": "includes_thirteenth",
				"fieldtype": "Check",
				"label": "This Run Includes 13th Month",
				"default": "0",
				"description": (
					"Check when this payroll run pays 13th-month pay. Submit calls "
					"thirteenth_month_pay and writes TH13 and TH13_TX. A December payroll "
					"does not pay it unless this is checked."
				),
			},
		],
	)
	salary_slip = _chain(
		"Salary Slip",
		"net_pay",
		[
			{
				"fieldname": "ph_control_section",
				"fieldtype": "Section Break",
				"label": "Philippine Payroll Controls",
			},
			{
				"fieldname": "ph_adjusted_tax_base",
				"fieldtype": "Currency",
				"label": "Adjusted Tax Base",
				"read_only": 1,
				"description": "Taxable earnings on this slip minus the employee SSS, PhilHealth, and Pag-IBIG shares on this slip. Non-taxable earnings are not in the starting figure. This is not the annualized base.",
			},
			{
				"fieldname": "ph_statutory_subtracted",
				"fieldtype": "Currency",
				"label": "Statutory Shares Subtracted",
				"read_only": 1,
				"non_negative": 1,
				"description": "Employee SSS, including a separate MPF column, PhilHealth, and Pag-IBIG on this slip.",
			},
			{
				"fieldname": "ph_deduction_shortfall",
				"fieldtype": "Small Text",
				"label": "Deduction Shortfall",
				"read_only": 1,
				"description": "Amounts cut so net pay is not negative. Statutory tax and contributions are not cut. Carry the shortfall on the loan or the authorization.",
			},
			{
				"fieldname": "ph_net_pay_note",
				"fieldtype": "Small Text",
				"label": "Net Pay Note",
				"read_only": 1,
				"description": "A zero net pay needs a written reason before submit.",
			},
			{
				"fieldname": "ph_calculator_note",
				"fieldtype": "Small Text",
				"label": "Calculator Note",
				"read_only": 1,
				"description": (
					"What payroll submit did with premiums, statutory shares, "
					"13th-month pay, and December annualization. Blank rates are not filled here."
				),
			},
		],
	)
	rows = (
		company
		+ branch
		+ employee
		+ holiday
		+ holiday_list
		+ payroll_period
		+ shift
		+ payroll_entry
		+ salary_slip
	)
	for row in rows:
		default = COMPANY_DEFAULTS.get(row.get("fieldname"))
		if default is not None:
			row["default"] = default
	return rows


def _component(
	name: str,
	abbr: str,
	component_type: str,
	description: str,
	*,
	tax: bool = False,
	payment_days: bool = False,
	variable_tax: bool = False,
	income_tax: bool = False,
	disabled: bool = False,
) -> dict:
	return {
		"doctype": "Salary Component",
		"name": name,
		"salary_component": name,
		"salary_component_abbr": abbr,
		"type": component_type,
		"description": description,
		"depends_on_payment_days": 1 if payment_days else 0,
		"is_tax_applicable": 1 if tax else 0,
		"variable_based_on_taxable_salary": 1 if variable_tax else 0,
		"is_income_tax_component": 1 if income_tax else 0,
		"exempted_from_income_tax": 0,
		"round_to_the_nearest_integer": 0,
		"statistical_component": 0,
		"do_not_include_in_total": 0,
		"remove_if_zero_valued": 0 if component_type == "Employer Contribution" else 1,
		"disabled": 1 if disabled else 0,
		"amount_based_on_formula": 0,
		"amount": 0,
	}


def _mwe(component: dict) -> dict:
	twin = dict(component)
	twin["name"] = component["name"] + " (MWE)"
	twin["salary_component"] = twin["name"]
	twin["salary_component_abbr"] = component["salary_component_abbr"] + "_MWE"
	twin["is_tax_applicable"] = 0
	twin["description"] = (
		"Minimum-wage-earner component. Current Frappe HR stores Is Tax Applicable "
		"on the Salary Component, and the structure row fetches it read-only, so "
		"this twin is how Structure A-MWE keeps the statutory minimum, COLA that is "
		"part of that minimum, overtime, night differential, and holiday pay out of "
		"the tax base. "
		+ component["description"]
	)
	return twin


def salary_components() -> list[dict]:
	basic = _component(
		"Basic Pay",
		"BASIC",
		"Earning",
		"Depends on Payment Days. Bimonthly structure rows use the formula base / 2, "
		"because Frappe scales this flag by the days inside the slip and a full "
		"cutoff would otherwise pay the whole monthly assignment. The monthly "
		"managerial structure uses base. This component has no formula of its own. "
		"The implied daily rate for premiums is monthly basic times 12, divided by "
		"Company eemr_factor (default 365), divided by 8. That rate is not a "
		"component formula.",
		tax=True,
		payment_days=True,
	)
	cola = _component(
		"COLA",
		"COLA",
		"Earning",
		"Do not add this to a structure unless the current wage order states a COLA "
		"separate from basic. No amount is stored. Excluded from 13th-month basic "
		"unless the wage order, a CBA, or a signed policy integrates it.",
		tax=True,
		payment_days=True,
	)
	premiums = [
		_component(
			"Ordinary Overtime",
			"OT_ORD",
			"Earning",
			PREMIUM_GAP
			+ " Extra 25 percent of the hourly basic rate for hours beyond eight on an ordinary day, when basic already paid those hours.",
			tax=True,
		),
		_component(
			"Rest Day or Special Day Overtime",
			"OT_RD",
			"Earning",
			PREMIUM_GAP
			+ " Extra overtime only, at the handbook multiple for a rest day or special day. Does not include the first-eight premium.",
			tax=True,
		),
		_component(
			"Regular Holiday Overtime",
			"OT_RH",
			"Earning",
			PREMIUM_GAP
			+ " Extra overtime only, at the regular-holiday multiple.",
			tax=True,
		),
		_component(
			"Night Differential",
			"ND",
			"Earning",
			PREMIUM_GAP
			+ " Extra 10 percent of the rate for hours between 22:00 and 06:00, stacked on that hour's statutory rate. night_hours_from_intervals counts a partial overlap. A shift that ends at 22:00 has none.",
			tax=True,
		),
		_component(
			"Rest Day Premium",
			"PREM_RD",
			"Earning",
			PREMIUM_GAP + " Extra 30 percent for the first eight hours on a rest day.",
			tax=True,
		),
		_component(
			"Special Non-Working Premium",
			"PREM_SND",
			"Earning",
			PREMIUM_GAP
			+ " Extra 30 percent for the first eight hours on a special non-working day.",
			tax=True,
		),
		_component(
			"Special Non-Working and Rest Day Premium",
			"PREM_SND_RD",
			"Earning",
			PREMIUM_GAP + " Extra 50 percent for the first eight hours.",
			tax=True,
		),
		_component(
			"Regular Holiday Premium",
			"PREM_RH",
			"Earning",
			PREMIUM_GAP
			+ " Monthly-paid: one daily rate for the first eight hours on a worked regular holiday, so the day totals 200 percent because basic already contains the day. Not another 200 percent on top of basic.",
			tax=True,
		),
		_component(
			"Unworked Regular Holiday",
			"HOL_UNW",
			"Earning",
			"Daily-paid only. One daily rate for an eligible unworked regular holiday. "
			"Not used on the monthly-paid structure, because basic already covers the day. "
			"regular_holiday_unworked_eligible applies the preceding-workday rule, including successive regular holidays. "
			+ PREMIUM_GAP,
			tax=True,
		),
		_component(
			"Double Holiday Adjustment",
			"HOL_DBL",
			"Earning",
			"Double-holiday amount from the handbook row, priced by the matrix onto this component. "
			+ PREMIUM_GAP,
			tax=True,
		),
	]
	de_minimis = [
		_component(
			"Monetized Vacation Leave within Ceiling",
			"VL_DM",
			"Earning",
			"Non-taxable only up to Company dm_monetized_vl_days (RR No. 29-2025: 12 days). Excess days are other benefits. No amount is stored on the component.",
		),
		_component(
			"Medical Cash Allowance to Dependents",
			"MEDDEP_DM",
			"Earning",
			"Ceiling is Company dm_medical_dependents_monthly. RR No. 29-2025 states P333.00 a month or P2,000.00 a semester. The company default is the monthly ceiling. No amount is stored on the component.",
		),
		_component(
			"Rice Subsidy",
			"RICE_DM",
			"Earning",
			"Ceiling is Company dm_rice_monthly. RR No. 29-2025: P2,500 or one 50 kg sack not more than P2,500 a month. For in-kind rice, check Do Not Include in Total so it is not paid again in cash. No amount is stored on the component.",
		),
		_component(
			"Uniform and Clothing Allowance",
			"UNIF_DM",
			"Earning",
			"Annual ceiling is Company dm_uniform_annual. RR No. 29-2025: P8,000. No amount is stored on the component.",
		),
		_component(
			"Medical Assistance",
			"MEDASS_DM",
			"Earning",
			"Annual ceiling is Company dm_medical_assistance_annual. RR No. 29-2025: P12,000. No amount is stored on the component.",
		),
		_component(
			"Laundry Allowance",
			"LAUND_DM",
			"Earning",
			"Monthly ceiling is Company dm_laundry_monthly. RR No. 29-2025: P400. No amount is stored on the component.",
		),
		_component(
			"Achievement Award",
			"ACHV_DM",
			"Earning",
			"RR No. 29-2025 allows cash, a gift certificate, or tangible personal property under a written plan. Ceiling is Company dm_achievement_award_annual. No amount is stored on the component.",
		),
		_component(
			"Gifts",
			"GIFT_DM",
			"Earning",
			"Annual ceiling is Company dm_gifts_annual. RR No. 29-2025: P6,000. No amount is stored on the component.",
		),
		_component(
			"Overtime and Night Meal Allowance",
			"MEAL_DM",
			"Earning",
			"Ceiling percent is Company dm_ot_meal_percent_of_regional_minimum (RR No. 29-2025: 30 percent), applied to Branch daily_minimum_basic. The wage amount stays blank until the wage order is copied. No amount is stored on the component.",
		),
		_component(
			"CBA and Productivity Incentive",
			"CBA_DM",
			"Earning",
			"Combined annual ceiling is Company dm_cba_productivity_annual. RR No. 29-2025: P12,000. No amount is stored on the component.",
		),
	]
	others = [
		_component(
			"Taxable Fixed Allowance",
			"ALLOW_TX",
			"Earning",
			"Disabled until O7 names the allowance. Duplicate this component once per fixed taxable allowance. Receipted business expenses are Expense Claims, not salary.",
			tax=True,
			disabled=True,
		),
		_component(
			"13th Month within Basket",
			"TH13",
			"Earning",
			"Not a formula of base divided by 12. thirteenth_month_pay sums basic earned on submitted slips for the calendar year, divides by 12, subtracts installments, and splits the balance against the transcribed exclusion basket. Payroll submit writes TH13 when the payroll entry includes 13th-month pay. A blank basket does not split the amount. Not a basis for SSS, PhilHealth, or Pag-IBIG.",
		),
		_component(
			"13th Month and Other Benefits Excess",
			"TH13_TX",
			"Earning",
			"The portion of 13th-month pay and other benefits above the exclusion basket. Tax applicable. The basket amount is Company exclusion_basket_amount after it is transcribed. A blank basket does not produce this line.",
			tax=True,
		),
		_component(
			"Separation Pay Excluded",
			"SEP_PAY",
			"Earning",
			SEP_GAP,
		),
		_component(
			"Separation or Gratuity Taxable",
			"SEP_TX",
			"Earning",
			"Policy payments that do not qualify under NIRC section 32(B)(6), including a resignation gratuity. separation_pay books a policy_amount here. Just cause does not.",
			tax=True,
		),
		_component(
			"Retirement Pay",
			"RET_PAY",
			"Earning",
			RET_GAP,
		),
	]
	deductions = [
		_component(
			"SSS Employee Share",
			"SSS_EE",
			"Deduction",
			"Not a percent of basic. lookup_sss_shares reads the Regular SS column of PH SSS Contribution Schedule (SSS Circular No. 2024-006). "
			+ SECOND_CUTOFF,
		),
		_component(
			"SSS MPF Employee",
			"SSS_MPF_EE",
			"Deduction",
			"Use only when the official collection list has a separate employee MPF column. If the employee column already includes MPF, leave this unused so the share is not taken twice. "
			+ SECOND_CUTOFF,
		),
		_component(
			"PhilHealth Employee Share",
			"PHIC_EE",
			"Deduction",
			"Employee half when Company phic_equal_sharing is set, on monthly basic salary bounded by the floor and ceiling transcribed from PhilHealth Advisory No. 2025-0002 and Advisory No. 2026-0042. Not prorated by payment days. No formula is stored. Payroll submit writes the share on the slip. "
			+ SECOND_CUTOFF,
		),
		_component(
			"Pag-IBIG Employee Share",
			"HDMF_EE",
			"Deduction",
			"Employee rate from the Company Pag-IBIG fields transcribed from Circular No. 460, applied to fund salary and capped at the maximum fund salary. The employer share is not deducted here. No formula is stored on the component. "
			+ SECOND_CUTOFF,
		),
		_component(
			"SSS Salary Loan",
			"SSS_LOAN",
			"Deduction",
			"Amortization from the SSS billing. Frappe does not compute SSS loan interest. Additional Salary. A liability, not a company receivable.",
		),
		_component(
			"Pag-IBIG Loan",
			"HDMF_LOAN",
			"Deduction",
			"Amortization the employer has agreed to deduct. Additional Salary. Remit to Pag-IBIG.",
		),
		_component(
			"Company Loan",
			"CO_LOAN",
			"Deduction",
			"Frappe Loan with Repay from Salary when Lending is installed. Otherwise Additional Salary. Not on the structure until that source exists.",
		),
		_component(
			"Other Authorized Deduction",
			"OTHER_DED",
			"Deduction",
			"Written authorization on file. No authorization, no amount.",
		),
		_component(
			"Withholding Tax on Compensation",
			"WHT",
			"Deduction",
			"Variable based on taxable salary. Needs an Income Tax Slab on every Salary Structure Assignment once this component is used. The slab is created only after PH Withholding Table is transcribed. Standard Tax Exemption Amount stays 0. Frappe's projection is not a centavo match to the BIR frequency table. Payroll submit replaces this line with december_annualization on the closing December slip and on final pay. The delta is not added on top of the figure already on the line.",
			variable_tax=True,
			income_tax=True,
		),
	]
	employer = [
		_component(
			"SSS Employer Share",
			"SSS_ER",
			"Employer Contribution",
			"Employer column of PH SSS Contribution Schedule. Not a percent of basic. Same second-cutoff timing as the employee share. Does not reduce net pay.",
		),
		_component(
			"SSS Employees Compensation",
			"SSS_EC",
			"Employer Contribution",
			"Employer-only EC column. Never deduct from the employee.",
		),
		_component(
			"SSS MPF Employer",
			"SSS_MPF_ER",
			"Employer Contribution",
			"Only when the official schedule and the collection list split MPF from regular SS. Otherwise leave unused.",
		),
		_component(
			"PhilHealth Employer Share",
			"PHIC_ER",
			"Employer Contribution",
			"Equal to the employee premium when Company phic_equal_sharing is set and T5 has been transcribed. Not a formula until then. Second cutoff only on a bimonthly payroll.",
		),
		_component(
			"Pag-IBIG Employer Share",
			"HDMF_ER",
			"Employer Contribution",
			"Employer rate in the blank Company Pag-IBIG fields. Not deducted from the employee. Second cutoff only on a bimonthly payroll.",
		),
	]
	mwe_sources = [basic, cola, *premiums]
	return [
		basic,
		cola,
		*premiums,
		*de_minimis,
		*others,
		*deductions,
		*employer,
		*[_mwe(row) for row in mwe_sources],
	]


def employment_types() -> list[dict]:
	names = [
		"Regular",
		"Probationary",
		"Project",
		"Seasonal",
		"Casual",
		"Fixed-term",
	]
	return [
		{
			"doctype": "Employment Type",
			"name": name,
			"employee_type_name": name,
		}
		for name in names
	]


def leave_types() -> list[dict]:
	def row(
		name: str,
		*,
		max_leaves: float | None = None,
		lwp: bool = False,
		encash: bool = False,
		include_holiday: bool = False,
		applicable_after: int = 0,
		continuous: int | None = None,
	) -> dict:
		payload = {
			"doctype": "Leave Type",
			"name": name,
			"leave_type_name": name,
			"is_lwp": 1 if lwp else 0,
			"is_ppl": 0,
			"is_earned_leave": 0,
			"is_compensatory": 0,
			"allow_encashment": 1 if encash else 0,
			"include_holiday": 1 if include_holiday else 0,
			"is_carry_forward": 0,
			"applicable_after": applicable_after,
		}
		if max_leaves is not None:
			payload["max_leaves_allowed"] = max_leaves
		if continuous is not None:
			payload["max_continuous_days_allowed"] = continuous
		return payload

	return [
		row("SIL", max_leaves=5, encash=True, applicable_after=365),
		row("Vacation Leave"),
		row("Sick Leave"),
		row("Maternity Leave", max_leaves=120, include_holiday=True, continuous=120),
		row(
			"Maternity Leave Without Pay",
			max_leaves=30,
			lwp=True,
			include_holiday=True,
			continuous=30,
		),
		row("Paternity Leave", max_leaves=7, include_holiday=True, continuous=7),
		row("Solo Parent Leave", max_leaves=7, continuous=7),
		row("VAWC Leave", max_leaves=10, continuous=10),
		row(
			"Special Leave for Women",
			max_leaves=60,
			include_holiday=True,
			continuous=60,
		),
		row("Leave Without Pay", lwp=True),
		row("Bereavement Leave"),
		row("Marriage Leave"),
		row("Birthday Leave"),
		row("Emergency Leave"),
	]


def _last_monday(year: int, month: int) -> date:
	if month == 12:
		cursor = date(year + 1, 1, 1) - timedelta(days=1)
	else:
		cursor = date(year, month + 1, 1) - timedelta(days=1)
	while cursor.weekday() != 0:
		cursor -= timedelta(days=1)
	return cursor


def _fixed_holidays(year: int) -> list[dict]:
	heroes = _last_monday(year, 8)
	rows = [
		(date(year, 1, 1), "New Year's Day"),
		(date(year, 4, 9), "Araw ng Kagitingan"),
		(date(year, 5, 1), "Labor Day"),
		(date(year, 6, 12), "Independence Day"),
		(heroes, "National Heroes Day"),
		(date(year, 11, 30), "Bonifacio Day"),
		(date(year, 12, 25), "Christmas Day"),
		(date(year, 12, 30), "Rizal Day"),
	]
	holidays = []
	for holiday_date, label in rows:
		holidays.append(
			{
				"doctype": "Holiday",
				"holiday_date": holiday_date.isoformat(),
				"description": (
					f"{label}. Fixed date in Article 94 as listed for this package. "
					"Confirm against the year's presidential proclamation before assignment."
				),
				"weekly_off": 0,
				"is_half_day": 0,
				"holiday_class": "Regular",
			}
		)
	return holidays


def holiday_lists() -> list[dict]:
	lists = []
	for year in (2026, 2027):
		name = f"PH Fixed Regular {year}"
		holidays = _fixed_holidays(year)
		lists.append(
			{
				"doctype": "Holiday List",
				"name": name,
				"holiday_list_name": name,
				"from_date": f"{year}-01-01",
				"to_date": f"{year}-12-31",
				"total_holidays": len(holidays),
				"proclamation_ref": "",
				"list_complete": 0,
				"holidays": holidays,
			}
		)
	return lists


def shift_types() -> list[dict]:
	return [
		{
			"doctype": "Shift Type",
			"name": "PH Ordinary Day",
			"start_time": "08:00:00",
			"end_time": "17:00:00",
			"unpaid_meal": "12:00-13:00",
			"enable_auto_attendance": 0,
			"allow_overtime": 0,
			"color": "Blue",
		}
	]


def notifications() -> list[dict]:
	return [
		{
			"doctype": "Notification",
			"name": "PH Probation ends in 30 days",
			"enabled": 1,
			"channel": "Email",
			"subject": "Probation ends in 30 days: {{ doc.employee_name }}",
			"document_type": "Employee",
			"event": "Days Before",
			"date_changed": "probation_end_date",
			"days_in_advance": 30,
			"condition_type": "Python",
			"condition": 'doc.employment_type == "Probationary" and doc.status == "Active"',
			"message": (
				"{{ doc.employee_name }} reaches probation_end_date on "
				"{{ doc.probation_end_date }}. HR changes Employment Type to Regular "
				"when the employee is regularized. This notification does not convert the type."
			),
			"recipients": [{"receiver_by_role": "HR Manager"}],
		},
		{
			"doctype": "Notification",
			"name": "PH Casual regularization review",
			"enabled": 1,
			"channel": "Email",
			"subject": "Casual regularization review: {{ doc.employee_name }}",
			"document_type": "Employee",
			"event": "Days Before",
			"date_changed": "regularization_review_date",
			"days_in_advance": 0,
			"condition_type": "Python",
			"condition": 'doc.employment_type == "Casual" and doc.status == "Active"',
			"message": (
				"{{ doc.employee_name }} is due for the one-year casual review on "
				"{{ doc.regularization_review_date }}. HR decides the employment type. "
				"This notification does not convert it."
			),
			"recipients": [{"receiver_by_role": "HR Manager"}],
		},
		{
			"doctype": "Notification",
			"name": "PH Statutory advisory check opened",
			"enabled": 1,
			"channel": "Email",
			"subject": "Statutory advisory check opened: {{ doc.name }}",
			"document_type": "Statutory Advisory Check",
			"event": "New",
			"condition_type": "Python",
			"condition": "not doc.is_template",
			"message": (
				"A Statutory Advisory Check ({{ doc.run_type }}) is open for "
				"{{ doc.payroll_month }}. Open each official source, attach the "
				"issuance, and mark every row No change or Change. "
				"This notification does not open the page."
			),
			"recipients": [{"receiver_by_role": "HR User"}],
		},
		{
			"doctype": "Notification",
			"name": "PH Statutory advisory change pending",
			"enabled": 1,
			"channel": "Email",
			"subject": "Statutory advisory check has a change: {{ doc.name }}",
			"document_type": "Statutory Advisory Check",
			"event": "Value Change",
			"value_changed": "status",
			"condition_type": "Python",
			"condition": 'doc.status == "Change pending"',
			"message": (
				"{{ doc.name }} is Change pending for {{ doc.payroll_month }}. "
				"The finance reviewer is a different user from the payroll officer "
				"who prepared the run."
			),
			"recipients": [{"receiver_by_role": "HR Manager"}],
		},
	]


def workflow_states() -> list[dict]:
	return [
		{
			"doctype": "Workflow State",
			"name": "PH Draft",
			"workflow_state_name": "PH Draft",
			"style": "Warning",
		},
		{
			"doctype": "Workflow State",
			"name": "PH Pending Review",
			"workflow_state_name": "PH Pending Review",
			"style": "Primary",
		},
		{
			"doctype": "Workflow State",
			"name": "PH Submitted",
			"workflow_state_name": "PH Submitted",
			"style": "Success",
		},
		{
			"doctype": "Workflow State",
			"name": "PH Cancelled",
			"workflow_state_name": "PH Cancelled",
			"style": "Danger",
		},
		{
			"doctype": "Workflow State",
			"name": "Draft",
			"workflow_state_name": "Draft",
			"style": "Warning",
		},
		{
			"doctype": "Workflow State",
			"name": "In review",
			"workflow_state_name": "In review",
			"style": "Primary",
		},
		{
			"doctype": "Workflow State",
			"name": "No change",
			"workflow_state_name": "No change",
			"style": "Success",
		},
		{
			"doctype": "Workflow State",
			"name": "Change pending",
			"workflow_state_name": "Change pending",
			"style": "Warning",
		},
		{
			"doctype": "Workflow State",
			"name": "Applied",
			"workflow_state_name": "Applied",
			"style": "Success",
		},
	]


def workflow_actions() -> list[dict]:
	return [
		{
			"doctype": "Workflow Action Master",
			"name": action,
			"workflow_action_name": action,
		}
		for action in (
			"PH Send for Review",
			"PH Submit Payroll",
			"PH Return to Preparer",
			"PH Cancel Payroll",
			"PH Send Advisory for Review",
			"PH Approve No Change",
			"PH Mark Change Pending",
			"PH Mark Applied",
			"PH Return Advisory to Preparer",
		)
	]


def workflows() -> list[dict]:
	return [
		{
			"doctype": "Workflow",
			"name": "PH Payroll Entry Review",
			"workflow_name": "PH Payroll Entry Review",
			"document_type": "Payroll Entry",
			"is_active": 0,
			"override_status": 0,
			"send_email_alert": 0,
			"workflow_state_field": "workflow_state",
			"states": [
				{
					"doctype": "Workflow Document State",
					"state": "PH Draft",
					"doc_status": "0",
					"allow_edit": "HR User",
				},
				{
					"doctype": "Workflow Document State",
					"state": "PH Pending Review",
					"doc_status": "0",
					"allow_edit": "HR Manager",
				},
				{
					"doctype": "Workflow Document State",
					"state": "PH Submitted",
					"doc_status": "1",
					"allow_edit": "HR Manager",
				},
				{
					"doctype": "Workflow Document State",
					"state": "PH Cancelled",
					"doc_status": "2",
					"allow_edit": "HR Manager",
				},
			],
			"transitions": [
				{
					"doctype": "Workflow Transition",
					"state": "PH Draft",
					"action": "PH Send for Review",
					"next_state": "PH Pending Review",
					"allowed": "HR User",
					"allow_self_approval": 1,
				},
				{
					"doctype": "Workflow Transition",
					"state": "PH Pending Review",
					"action": "PH Submit Payroll",
					"next_state": "PH Submitted",
					"allowed": "HR Manager",
					"allow_self_approval": 0,
				},
				{
					"doctype": "Workflow Transition",
					"state": "PH Pending Review",
					"action": "PH Return to Preparer",
					"next_state": "PH Draft",
					"allowed": "HR Manager",
					"allow_self_approval": 1,
				},
				{
					"doctype": "Workflow Transition",
					"state": "PH Submitted",
					"action": "PH Cancel Payroll",
					"next_state": "PH Cancelled",
					"allowed": "HR Manager",
					"allow_self_approval": 1,
				},
			],
		},
		{
			"doctype": "Workflow",
			"name": "PH Statutory Advisory Check",
			"workflow_name": "PH Statutory Advisory Check",
			"document_type": "Statutory Advisory Check",
			"is_active": 1,
			"override_status": 0,
			"send_email_alert": 0,
			"workflow_state_field": "status",
			"states": [
				{
					"doctype": "Workflow Document State",
					"state": "Draft",
					"doc_status": "0",
					"allow_edit": "HR User",
				},
				{
					"doctype": "Workflow Document State",
					"state": "In review",
					"doc_status": "0",
					"allow_edit": "HR Manager",
				},
				{
					"doctype": "Workflow Document State",
					"state": "Change pending",
					"doc_status": "0",
					"allow_edit": "HR User",
				},
				{
					"doctype": "Workflow Document State",
					"state": "No change",
					"doc_status": "1",
					"allow_edit": "HR Manager",
				},
				{
					"doctype": "Workflow Document State",
					"state": "Applied",
					"doc_status": "1",
					"allow_edit": "HR Manager",
				},
			],
			"transitions": [
				{
					"doctype": "Workflow Transition",
					"state": "Draft",
					"action": "PH Send Advisory for Review",
					"next_state": "In review",
					"allowed": "HR User",
					"allow_self_approval": 1,
				},
				{
					"doctype": "Workflow Transition",
					"state": "In review",
					"action": "PH Approve No Change",
					"next_state": "No change",
					"allowed": "HR Manager",
					"allow_self_approval": 0,
				},
				{
					"doctype": "Workflow Transition",
					"state": "In review",
					"action": "PH Mark Change Pending",
					"next_state": "Change pending",
					"allowed": "HR Manager",
					"allow_self_approval": 0,
				},
				{
					"doctype": "Workflow Transition",
					"state": "Change pending",
					"action": "PH Mark Applied",
					"next_state": "Applied",
					"allowed": "HR Manager",
					"allow_self_approval": 0,
				},
				{
					"doctype": "Workflow Transition",
					"state": "In review",
					"action": "PH Return Advisory to Preparer",
					"next_state": "Draft",
					"allowed": "HR Manager",
					"allow_self_approval": 1,
				},
				{
					"doctype": "Workflow Transition",
					"state": "Change pending",
					"action": "PH Return Advisory to Preparer",
					"next_state": "Draft",
					"allowed": "HR Manager",
					"allow_self_approval": 1,
				},
			],
		},
	]


def sss_schedules() -> list[dict]:
	return [sss_schedule()]


def withholding_tables() -> list[dict]:
	return [withholding_table()]


def frequency_withholding_tables() -> list[dict]:
	return frequency_tables()


def _earning(component: str, abbr: str, payroll_frequency: str) -> dict:
	return {
		"doctype": "Salary Detail",
		"salary_component": component,
		"abbr": abbr,
		"amount_based_on_formula": 1,
		"formula": basic_pay_formula(payroll_frequency),
		"amount": 0,
	}


def _deduction(component: str, abbr: str) -> dict:
	return {
		"doctype": "Salary Detail",
		"salary_component": component,
		"abbr": abbr,
		"amount_based_on_formula": 0,
		"amount": 0,
	}


def salary_structures() -> list[dict]:
	return [
		{
			"doctype": "Salary Structure",
			"name": "PH Monthly-Paid Rank and File",
			"payroll_frequency": "Bimonthly",
			"currency": "PHP",
			"is_active": "Yes",
			"salary_slip_based_on_timesheet": 0,
			"earnings": [_earning("Basic Pay", "BASIC", "Bimonthly")],
			"deductions": [_deduction("Withholding Tax on Compensation", "WHT")],
			"employer_contributions": [],
		},
		{
			"doctype": "Salary Structure",
			"name": "PH Monthly-Paid MWE",
			"payroll_frequency": "Bimonthly",
			"currency": "PHP",
			"is_active": "Yes",
			"salary_slip_based_on_timesheet": 0,
			"earnings": [_earning("Basic Pay (MWE)", "BASIC_MWE", "Bimonthly")],
			"deductions": [_deduction("Withholding Tax on Compensation", "WHT")],
			"employer_contributions": [],
		},
		{
			"doctype": "Salary Structure",
			"name": "PH Managerial",
			"payroll_frequency": "Monthly",
			"currency": "PHP",
			"is_active": "Yes",
			"salary_slip_based_on_timesheet": 0,
			"earnings": [_earning("Basic Pay", "BASIC", "Monthly")],
			"deductions": [_deduction("Withholding Tax on Compensation", "WHT")],
			"employer_contributions": [],
		},
	]


FIXTURE_BUILDERS = [
	("01_custom_field.json", custom_fields),
	("02_employment_type.json", employment_types),
	("03_salary_component.json", salary_components),
	("04_leave_type.json", leave_types),
	("05_shift_type.json", shift_types),
	("06_holiday_list.json", holiday_lists),
	("07_notification.json", notifications),
	("08_workflow_state.json", workflow_states),
	("09_workflow_action_master.json", workflow_actions),
	("10_workflow.json", workflows),
	("11_ph_sss_contribution_schedule.json", sss_schedules),
	("12_ph_withholding_table.json", withholding_tables),
	("13_ph_frequency_withholding_table.json", frequency_withholding_tables),
]


if __name__ == "__main__":
	write_all()
