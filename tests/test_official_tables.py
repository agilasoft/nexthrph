"""Loaded fixtures match the issuances named in the decision note. No site is required.

Daily withholding is not asserted as a figure. That table was left blank.
Alphalist widths are on the layout read from RMC No. 25-2024 Annex A.
2316 coordinates are not asserted, because the September 2021 ENCS does not print them.
"""

from __future__ import annotations

import json
import os
import unittest
from decimal import Decimal

from nexthrph.contributions import pagibig_premium, philhealth_premium
from nexthrph.sss_lookup import SSSRow, lookup_sss_shares
from nexthrph.tax import Bracket, frequency_withholding, graduated_tax

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIXTURES = os.path.join(ROOT, "nexthrph", "fixtures")


def _load(name: str):
	with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
		return json.load(handle)


def _fields() -> dict:
	rows = _load("01_custom_field.json")
	return {row["fieldname"]: row for row in rows if row["dt"] == "Company"}


def _sss_rows() -> list[SSSRow]:
	schedule = _load("11_ph_sss_contribution_schedule.json")[0]
	return [
		SSSRow(
			compensation_from=row["compensation_from"],
			compensation_to=row["compensation_to"],
			monthly_salary_credit=row["monthly_salary_credit"],
			employee_share=row["employee_share"],
			employer_share=row["employer_share"],
			ec=row["ec"],
			mpf_employee=row["mpf_employee"],
			mpf_employer=row["mpf_employer"],
		)
		for row in schedule["rows"]
	]


class OfficialTableTests(unittest.TestCase):
	def test_sss_spot_rows_match_circular_2024_006(self) -> None:
		schedule = _load("11_ph_sss_contribution_schedule.json")[0]
		self.assertEqual(schedule["circular_ref"], "SSS Circular No. 2024-006")
		self.assertEqual(schedule["issuance_date"], "2024-12-19")
		self.assertEqual(schedule["effective_from"], "2025-01-01")
		rows = _sss_rows()
		# Compensation, then MSC, employee regular SS, employer regular SS, EC, employee MPF, employer MPF.
		# Read from the circular's table: the first band, the 5,250 band, the EC change, the MPF change, and the open top row.
		spots = {
			Decimal("1000"): (5000, 250, 500, 10, 0, 0),
			Decimal("5249.99"): (5000, 250, 500, 10, 0, 0),
			Decimal("5250"): (5500, 275, 550, 10, 0, 0),
			Decimal("14749.99"): (14500, 725, 1450, 10, 0, 0),
			Decimal("14750"): (15000, 750, 1500, 30, 0, 0),
			Decimal("20249.99"): (20000, 1000, 2000, 30, 0, 0),
			Decimal("20250"): (20500, 1000, 2000, 30, 25, 50),
			Decimal("34750"): (35000, 1000, 2000, 30, 750, 1500),
			Decimal("40000"): (35000, 1000, 2000, 30, 750, 1500),
		}
		for compensation, expected in spots.items():
			shares = lookup_sss_shares(compensation, rows)
			actual = (
				shares.monthly_salary_credit,
				shares.employee_share,
				shares.employer_share,
				shares.ec,
				shares.mpf_employee,
				shares.mpf_employer,
			)
			self.assertEqual(actual, tuple(Decimal(str(item)) for item in expected), compensation)
			self.assertNotEqual(shares.employee_share, compensation * Decimal("0.05"))

	def test_sss_rows_follow_the_printed_grid(self) -> None:
		loaded = _load("11_ph_sss_contribution_schedule.json")[0]["rows"]
		self.assertEqual(len(loaded), 61)
		previous_end = None
		for index, row in enumerate(loaded):
			msc = Decimal(5000 + index * 500)
			self.assertEqual(Decimal(str(row["monthly_salary_credit"])), msc)
			regular = min(msc, Decimal(20000))
			mpf = msc - regular
			self.assertEqual(Decimal(str(row["employee_share"])), regular * Decimal("0.05"))
			self.assertEqual(Decimal(str(row["employer_share"])), regular * Decimal("0.10"))
			self.assertEqual(Decimal(str(row["mpf_employee"])), mpf * Decimal("0.05"))
			self.assertEqual(Decimal(str(row["mpf_employer"])), mpf * Decimal("0.10"))
			self.assertEqual(Decimal(str(row["ec"])), Decimal(10) if msc <= Decimal(14500) else Decimal(30))
			start = Decimal(str(row["compensation_from"]))
			if index == 0:
				self.assertEqual(start, Decimal(0))
				self.assertEqual(Decimal(str(row["compensation_to"])), Decimal("5249.99"))
			elif index == 60:
				self.assertEqual(start, Decimal(34750))
				self.assertIsNone(row["compensation_to"])
			else:
				self.assertEqual(start, msc - Decimal(250))
				self.assertEqual(Decimal(str(row["compensation_to"])), msc + Decimal("249.99"))
			if previous_end is not None:
				self.assertEqual(start, previous_end + Decimal("0.01"))
			previous_end = None if row["compensation_to"] is None else Decimal(str(row["compensation_to"]))

	def test_philhealth_defaults_match_the_advisories(self) -> None:
		fields = _fields()
		self.assertEqual(fields["phic_premium_rate"]["default"], "5")
		self.assertEqual(fields["phic_income_floor"]["default"], "10000")
		self.assertEqual(fields["phic_income_ceiling"]["default"], "100000")
		self.assertIn("2025-0002", fields["philhealth_advisory_ref"]["default"])
		self.assertIn("2026-0042", fields["philhealth_advisory_ref"]["default"])
		self.assertIn("21 July 2026", fields["philhealth_advisory_ref"]["default"])
		common = {
			"premium_rate": fields["phic_premium_rate"]["default"],
			"income_floor": fields["phic_income_floor"]["default"],
			"income_ceiling": fields["phic_income_ceiling"]["default"],
		}
		floor = philhealth_premium(monthly_basic=8000, **common)
		self.assertEqual(floor.premium, Decimal("500.00"))
		self.assertEqual(floor.employee_share, Decimal("250.00"))
		self.assertEqual(floor.employer_share, Decimal("250.00"))
		middle = philhealth_premium(monthly_basic=30000, **common)
		self.assertEqual(middle.premium, Decimal("1500.00"))
		ceiling = philhealth_premium(monthly_basic=150000, **common)
		self.assertEqual(ceiling.premium, Decimal("5000.00"))
		self.assertEqual(ceiling.employee_share, Decimal("2500.00"))

	def test_pagibig_defaults_match_circular_460(self) -> None:
		fields = _fields()
		self.assertEqual(fields["hdmf_ee_rate_low"]["default"], "1")
		self.assertEqual(fields["hdmf_ee_rate_high"]["default"], "2")
		self.assertEqual(fields["hdmf_er_rate"]["default"], "2")
		self.assertEqual(fields["hdmf_fund_salary_threshold"]["default"], "1500")
		self.assertEqual(fields["hdmf_max_fund_salary"]["default"], "10000")
		self.assertIn("460", fields["hdmf_circular_ref"]["default"])
		self.assertIn("15 January 2024", fields["hdmf_circular_ref"]["default"])
		common = {
			"employee_rate_low": fields["hdmf_ee_rate_low"]["default"],
			"employee_rate_high": fields["hdmf_ee_rate_high"]["default"],
			"employer_rate": fields["hdmf_er_rate"]["default"],
			"fund_salary_threshold": fields["hdmf_fund_salary_threshold"]["default"],
			"maximum_fund_salary": fields["hdmf_max_fund_salary"]["default"],
		}
		low = pagibig_premium(fund_salary=1500, **common)
		self.assertEqual(low.employee_share, Decimal("15.00"))
		self.assertEqual(low.employer_share, Decimal("30.00"))
		high = pagibig_premium(fund_salary=1500.01, **common)
		self.assertEqual(high.employee_share, Decimal("30.00"))
		self.assertEqual(high.employer_share, Decimal("30.00"))
		capped = pagibig_premium(fund_salary=50000, **common)
		self.assertEqual(capped.base, Decimal("10000.00"))
		self.assertEqual(capped.employee_share, Decimal("200.00"))
		self.assertEqual(capped.employer_share, Decimal("200.00"))

	def test_annual_brackets_match_ra_10963(self) -> None:
		table = _load("12_ph_withholding_table.json")[0]
		self.assertEqual(table["issuance_ref"], "RA No. 10963")
		self.assertEqual(table["issuance_date"], "2017-12-19")
		self.assertEqual(table["effective_from"], "2023-01-01")
		self.assertEqual(table["standard_tax_exemption_amount"], 0)
		brackets = [
			Bracket(row["from_amount"], row["to_amount"], row["percent_deduction"])
			for row in table["brackets"]
		]
		self.assertEqual(
			[(row.from_amount, row.to_amount, row.percent) for row in brackets],
			[
				(0, 250000, 0),
				(250000, 400000, 15),
				(400000, 800000, 20),
				(800000, 2000000, 25),
				(2000000, 8000000, 30),
				(8000000, None, 35),
			],
		)
		self.assertEqual(graduated_tax(250000, brackets), Decimal("0.00"))
		self.assertEqual(graduated_tax(400000, brackets), Decimal("22500.00"))
		self.assertEqual(graduated_tax(800000, brackets), Decimal("102500.00"))
		self.assertEqual(graduated_tax(2000000, brackets), Decimal("402500.00"))
		self.assertEqual(graduated_tax(8000000, brackets), Decimal("2202500.00"))
		self.assertEqual(graduated_tax(9000000, brackets), Decimal("2552500.00"))
		open_top = [Bracket(row.from_amount, 0 if row.to_amount is None else row.to_amount, row.percent) for row in brackets]
		self.assertEqual(graduated_tax(9000000, open_top), Decimal("2552500.00"))

	def test_frequency_tables_match_annex_e(self) -> None:
		tables = {row["frequency"]: row for row in _load("13_ph_frequency_withholding_table.json")}
		monthly = tables["Monthly"]
		self.assertEqual(monthly["issuance_ref"], "RR No. 11-2018 Annex E")
		self.assertEqual(monthly["issuance_date"], "2018-01-31")
		self.assertEqual(monthly["effective_from"], "2023-01-01")
		rows = monthly["rows"]
		self.assertEqual(rows[0]["compensation_to"], 20833)
		self.assertEqual(rows[0]["fixed_tax"], 0)
		self.assertEqual(rows[2]["fixed_tax"], 1875)
		self.assertEqual(rows[2]["percent_of_excess"], 20)
		self.assertEqual(rows[2]["excess_over"], 33333)
		self.assertEqual(rows[5]["fixed_tax"], 183541.8)
		self.assertEqual(rows[5]["percent_of_excess"], 35)
		self.assertEqual(rows[5]["excess_over"], 666667)
		self.assertIsNone(rows[5]["compensation_to"])
		self.assertEqual(frequency_withholding(20833, rows, frequency="Monthly"), Decimal("0.00"))
		self.assertEqual(frequency_withholding(25000, rows, frequency="Monthly"), Decimal("625.05"))
		self.assertEqual(frequency_withholding(33333, rows, frequency="Monthly"), Decimal("1875.00"))
		semi = tables["Semi-monthly"]["rows"]
		self.assertEqual(semi[2]["fixed_tax"], 937.5)
		self.assertEqual(semi[2]["excess_over"], 16667)
		self.assertEqual(frequency_withholding(10417, semi, frequency="Semi-monthly"), Decimal("0.00"))
		weekly = tables["Weekly"]["rows"]
		self.assertEqual(weekly[2]["fixed_tax"], 432.6)
		self.assertEqual(weekly[2]["excess_over"], 7692)
		self.assertEqual(weekly[5]["fixed_tax"], 42355.65)
		self.assertEqual(frequency_withholding(4808, weekly, frequency="Weekly"), Decimal("0.00"))
		self.assertEqual(frequency_withholding("4808.01", weekly, frequency="Weekly"), Decimal("0.00"))

	def test_daily_annex_e_column_six_is_not_loaded(self) -> None:
		daily = next(row for row in _load("13_ph_frequency_withholding_table.json") if row["frequency"] == "Daily")
		self.assertEqual(daily["rows"], [])
		self.assertIn("6,034.00.30", daily["notes"])
		self.assertEqual(daily["issuance_ref"], "RR No. 11-2018 Annex E")

	def test_basket_and_de_minimis_match_the_issuances(self) -> None:
		fields = _fields()
		self.assertEqual(fields["exclusion_basket_amount"]["default"], "90000")
		periods = [
			row for row in _load("01_custom_field.json")
			if row["fieldname"] == "exclusion_basket_amount" and row["dt"] == "Payroll Period"
		]
		self.assertEqual(periods[0]["default"], "90000")
		self.assertEqual(fields["o8_de_minimis_rr_ref"]["default"], "RR No. 29-2025 (27 October 2025)")
		expected = {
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
		for fieldname, default in expected.items():
			self.assertEqual(fields[fieldname]["default"], default, fieldname)
		government = fields["dm_government_monetized_leave"]
		self.assertEqual(government["fieldtype"], "Currency")
		self.assertNotIn("default", government)
		self.assertIn("paragraph (b)", government["description"])
		self.assertIn("No package default", government["description"])
		self.assertIn("P2,000.00", fields["dm_medical_dependents_monthly"]["description"])
