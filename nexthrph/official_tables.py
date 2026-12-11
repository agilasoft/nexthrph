"""Official figures transcribed for the fixtures.

Each peso or rate is taken from the issuance named on the record. A figure
that the issuance does not state is not filled in here.
"""

from __future__ import annotations

from decimal import Decimal

SSS_CIRCULAR_REF = "SSS Circular No. 2024-006 (19 December 2024)"
SSS_SOURCE_URL = "https://www.sss.gov.ph/wp-content/uploads/2024/12/CI-2024-006-Publication.pdf"
SSS_EFFECTIVE_FROM = "2025-01-01"
SSS_ISSUANCE_DATE = "2024-12-19"

PHILHEALTH_ADVISORY_REF = "Advisory No. 2025-0002; Advisory No. 2026-0042 (21 July 2026)"
PAGIBIG_CIRCULAR_REF = "Circular No. 460 (15 January 2024)"
BIR_ANNUAL_REF = "RA No. 10963 sec. 24(A) (19 December 2017)"
BIR_ANNEX_E_REF = "RR No. 11-2018 Annex E (31 January 2018)"
BIR_WHT_REF = "RA No. 10963 sec. 24(A); RR No. 11-2018 Annex E"
DE_MINIMIS_REF = "RR No. 29-2025 (27 October 2025)"
BASKET_REF = "RA No. 10963 sec. 32(B)(7)(e); RMC No. 107-2024 (16 September 2024)"

ANNEX_E_URL = "https://bir-cdn.bir.gov.ph/local/pdf/Annex%20E%20RR%2011-2018.pdf"
RA_10963_URL = "https://issuances-library.senate.gov.ph/legislative%2Bissuances/Republic%20Act%20No.%2010963"
DE_MINIMIS_URL = "https://bir-cdn.bir.gov.ph/BIR/pdf/RR%20No.%2029-2025.pdf"

# Company and Payroll Period custom-field defaults. Currency and percent
# values are the strings Frappe stores on the Custom Field.
COMPANY_DEFAULTS = {
	"sss_circular_ref": SSS_CIRCULAR_REF,
	"philhealth_advisory_ref": PHILHEALTH_ADVISORY_REF,
	"hdmf_circular_ref": PAGIBIG_CIRCULAR_REF,
	"bir_wht_table_ref": BIR_WHT_REF,
	"exclusion_basket_amount": "90000",
	"phic_premium_rate": "5",
	"phic_income_floor": "10000",
	"phic_income_ceiling": "100000",
	"hdmf_ee_rate_low": "1",
	"hdmf_ee_rate_high": "2",
	"hdmf_er_rate": "2",
	"hdmf_fund_salary_threshold": "1500",
	"hdmf_max_fund_salary": "10000",
	"dm_monetized_vl_days": "12",
	"dm_medical_dependents_monthly": "333.00",
	"dm_rice_monthly": "2500",
	"dm_uniform_annual": "8000",
	"dm_medical_assistance_annual": "12000",
	"dm_laundry_monthly": "400",
	"dm_achievement_award_annual": "12000",
	"dm_gifts_annual": "6000",
	"dm_ot_meal_percent_of_regional_minimum": "30",
	"dm_cba_productivity_annual": "12000",
}


def json_amount(value: Decimal | None) -> int | float | None:
	"""A JSON number that round-trips to the same centavos."""
	if value is None:
		return None
	if value == value.to_integral_value():
		return int(value)
	number = float(value)
	if Decimal(str(number)) != value:
		raise ValueError(f"{value} is not a safe JSON number")
	return number


def _peso(value: object) -> Decimal | None:
	if value is None:
		return None
	return Decimal(str(value))


def sss_contribution_rows() -> list[dict]:
	"""Business-employer rows of Circular No. 2024-006, effective January 2025.

	The printed grid is one monthly salary credit from 5,000 to 35,000 in
	steps of 500. Regular SS is 10 percent employer and 5 percent employee
	of the salary credit up to 20,000. The salary credit above 20,000 is the
	MPF column, split the same way. EC is 10 through salary credit 14,500
	and 30 from 15,000. A dash in an MPF cell is 0. The total columns on the
	circular are not stored.
	"""
	rows = []
	for index in range(61):
		msc = Decimal(5000 + index * 500)
		if index == 0:
			start: Decimal | None = Decimal(0)
			end: Decimal | None = Decimal("5249.99")
		elif index == 60:
			start = Decimal(34750)
			end = None
		else:
			start = msc - Decimal(250)
			end = msc + Decimal("249.99")
		regular = min(msc, Decimal(20000))
		mpf = msc - regular
		ec = Decimal(10) if msc <= Decimal(14500) else Decimal(30)
		rows.append(
			{
				"doctype": "PH SSS Contribution Row",
				"compensation_from": json_amount(start),
				"compensation_to": json_amount(end),
				"monthly_salary_credit": json_amount(msc),
				"employee_share": json_amount(regular * Decimal("0.05")),
				"employer_share": json_amount(regular * Decimal("0.10")),
				"ec": json_amount(ec),
				"mpf_employee": json_amount(mpf * Decimal("0.05")),
				"mpf_employer": json_amount(mpf * Decimal("0.10")),
			}
		)
	return rows


def sss_schedule() -> dict:
	return {
		"doctype": "PH SSS Contribution Schedule",
		"name": "SSS schedule - transcribe from sss.gov.ph",
		"schedule_name": "SSS schedule - transcribe from sss.gov.ph",
		"effective_from": SSS_EFFECTIVE_FROM,
		"issuance_date": SSS_ISSUANCE_DATE,
		"circular_ref": "SSS Circular No. 2024-006",
		"source_url": SSS_SOURCE_URL,
		"notes": (
			"SSS Circular No. 2024-006, dated 19 December 2024, for business "
			"employers and employees. Effective January 2025. employee_share and "
			"employer_share are the Regular SS columns. mpf_employee and "
			"mpf_employer are the MPF columns; a dash on the circular is 0. ec is "
			"the EC column. The total columns are not stored, so MPF is not added "
			"twice. The top row has no compensation ceiling. Household, "
			"self-employed, voluntary, and OFW schedules are other circulars."
		),
		"rows": sss_contribution_rows(),
	}


def annual_brackets() -> list[dict]:
	"""NIRC section 24(A)(2)(a) as amended by RA No. 10963, from 1 January 2023.

	The register stores the marginal percent. The statute's fixed peso amounts
	are the tax at the top of the preceding band, which the marginal walk produces.
	"""
	bands = (
		(0, "250000", 0, "Not over P250,000: 0%."),
		(
			"250000",
			"400000",
			15,
			"Over P250,000 but not over P400,000: 15% of the excess over P250,000.",
		),
		(
			"400000",
			"800000",
			20,
			"Over P400,000 but not over P800,000: P22,500 plus 20% of the excess over P400,000.",
		),
		(
			"800000",
			"2000000",
			25,
			"Over P800,000 but not over P2,000,000: P102,500 plus 25% of the excess over P800,000.",
		),
		(
			"2000000",
			"8000000",
			30,
			"Over P2,000,000 but not over P8,000,000: P402,500 plus 30% of the excess over P2,000,000.",
		),
		(
			"8000000",
			None,
			35,
			"Over P8,000,000: P2,202,500 plus 35% of the excess over P8,000,000.",
		),
	)
	rows = []
	for start, end, percent, note in bands:
		rows.append(
			{
				"doctype": "PH Withholding Bracket",
				"from_amount": json_amount(_peso(start)),
				"to_amount": json_amount(_peso(end)),
				"percent_deduction": percent,
				"notes": note,
			}
		)
	return rows


def withholding_table() -> dict:
	return {
		"doctype": "PH Withholding Table",
		"name": "BIR compensation tax - transcribe from bir.gov.ph",
		"table_name": "BIR compensation tax - transcribe from bir.gov.ph",
		"effective_from": "2023-01-01",
		"issuance_date": "2017-12-19",
		"issuance_ref": "RA No. 10963",
		"source_url": RA_10963_URL,
		"standard_tax_exemption_amount": 0,
		"notes": (
			"NIRC section 24(A)(2)(a) as amended by Republic Act No. 10963, "
			"approved 19 December 2017. Tax schedule effective 1 January 2023 "
			"and onwards. Marginal percents only. The statute's fixed amounts "
			"are the tax at the top of the preceding band. Standard Tax Exemption "
			"Amount stays 0. Daily, weekly, semi-monthly, and monthly rows are "
			"RR No. 11-2018 Annex E, on PH Frequency Withholding Table."
		),
		"brackets": annual_brackets(),
	}


def _frequency_rows(bands: tuple) -> list[dict]:
	rows = []
	for start, end, fixed, percent, excess in bands:
		rows.append(
			{
				"doctype": "PH Frequency Withholding Row",
				"compensation_from": json_amount(_peso(start)),
				"compensation_to": json_amount(_peso(end)),
				"fixed_tax": json_amount(_peso(fixed)),
				"percent_of_excess": percent,
				"excess_over": json_amount(_peso(excess)),
			}
		)
	return rows


# Annex E prints the zero-band ceiling again as the start of the next band.
# That next band is stored one centavo later, so one compensation amount matches
# one row. At the printed peso the percent of the excess is zero either way.
# A band that ends on a whole peso, when the next printed band starts on the
# next whole peso, is stored through that peso plus 0.99.
_WEEKLY = (
	(0, "4808", 0, 0, 0),
	("4808.01", "7691.99", 0, 15, "4808"),
	("7692", "15384.99", "432.60", 20, "7692"),
	("15385", "38461.99", "1971.20", 25, "15385"),
	("38462", "153845.99", "7740.45", 30, "38462"),
	("153846", None, "42355.65", 35, "153846"),
)
_SEMI_MONTHLY = (
	(0, "10417", 0, 0, 0),
	("10417.01", "16666.99", 0, 15, "10417"),
	("16667", "33332.99", "937.50", 20, "16667"),
	("33333", "83332.99", "4270.70", 25, "33333"),
	("83333", "333332.99", "16770.70", 30, "83333"),
	("333333", None, "91770.70", 35, "333333"),
)
_MONTHLY = (
	(0, "20833", 0, 0, 0),
	("20833.01", "33332.99", 0, 15, "20833"),
	("33333", "66666.99", "1875", 20, "33333"),
	("66667", "166666.99", "8541.80", 25, "66667"),
	("166667", "666666.99", "33541.80", 30, "166667"),
	("666667", None, "183541.80", 35, "666667"),
)

_FREQUENCY_NOTES = (
	"RR No. 11-2018 Annex E, revised withholding tax table effective "
	"1 January 2023 and onwards. The zero-rate band includes the printed "
	"threshold. The next band starts one centavo later so one compensation "
	"amount matches one row. Where the annex ends a band on a whole peso and "
	"the next band starts on the next whole peso, the stored ceiling is that "
	"peso plus 0.99. These rows are not copied onto the Income Tax Slab."
)

_DAILY_NOTES = (
	"RR No. 11-2018 Annex E was read from bir.gov.ph. Column 6 of the daily "
	"table prints \"P 6,034.00.30\", which is not a single peso amount. Daily "
	"rows are not loaded. Weekly, semi-monthly, and monthly rows from the same "
	"annex are loaded. Check a republished Annex E before typing the daily grid."
)


def frequency_tables() -> list[dict]:
	loaded = {
		"Weekly": _frequency_rows(_WEEKLY),
		"Semi-monthly": _frequency_rows(_SEMI_MONTHLY),
		"Monthly": _frequency_rows(_MONTHLY),
	}
	tables = []
	for frequency in ("Daily", "Weekly", "Semi-monthly", "Monthly"):
		name = f"BIR {frequency.lower()} withholding - transcribe from bir.gov.ph"
		rows = loaded.get(frequency, [])
		table = {
			"doctype": "PH Frequency Withholding Table",
			"name": name,
			"table_name": name,
			"frequency": frequency,
			"issuance_date": "2018-01-31",
			"issuance_ref": "RR No. 11-2018 Annex E",
			"source_url": ANNEX_E_URL,
			"notes": _FREQUENCY_NOTES if rows else _DAILY_NOTES,
			"rows": rows,
		}
		if rows:
			table["effective_from"] = "2023-01-01"
		tables.append(table)
	return tables
