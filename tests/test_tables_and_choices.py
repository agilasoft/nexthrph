"""Site-free tests for table-driven statutory amounts, layouts, and employer choices."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from nexthrph.contributions import pagibig_premium, philhealth_premium
from nexthrph.de_minimis import classify_de_minimis, overtime_meal_ceiling, split_de_minimis
from nexthrph.employer_choices import (
	LOAN_SHORTFALL_ORDER,
	PRIOR_GROSS,
	PRIOR_TAXABLE,
	SIL_PROPORTIONATE,
	TAX_METHOD_FREQUENCY,
	TAX_METHOD_SLAB,
	ChoiceRequired,
	TaxAgentSignoff,
	TaxAgentSignoffMissing,
	merged_choices,
	package_defaults,
	require_payroll_input,
	require_sil_vehicle,
	require_tax_agent_signoff,
)
from nexthrph.filings import (
	FilingRow,
	LayoutIncomplete,
	alphalist_filename,
	bir_2316,
	emit_alphalist_dat,
	map_form_2316,
	render_bank_layout,
	require_2316_coordinates,
	shipped_layout,
)
from nexthrph.sil import accrued_service_incentive_leave
from nexthrph.sss_lookup import sss_shares_for_cutoff
from nexthrph.tax import (
	Bracket,
	compensation_tax,
	december_annualization,
	frequency_withholding,
	go_live_withholding,
	resolve_prior_employer,
)

_NONTAX = (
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
_TAXABLE = (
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


class ContributionTests(unittest.TestCase):
	def test_philhealth_uses_the_transcribed_bounds_and_ignores_days(self) -> None:
		low = philhealth_premium(
			monthly_basic=50,
			premium_rate=4,
			income_floor=100,
			income_ceiling=1000,
			days_worked=1,
		)
		mid = philhealth_premium(
			monthly_basic=500,
			premium_rate=4,
			income_floor=100,
			income_ceiling=1000,
			days_worked=1,
		)
		high = philhealth_premium(
			monthly_basic=5000,
			premium_rate=4,
			income_floor=100,
			income_ceiling=1000,
		)
		self.assertEqual(low.base, Decimal("100.00"))
		self.assertEqual(low.premium, Decimal("4.00"))
		self.assertEqual(low.employee_share, Decimal("2.00"))
		self.assertEqual(low.employer_share, Decimal("2.00"))
		self.assertEqual(mid.premium, Decimal("20.00"))
		self.assertEqual(high.base, Decimal("1000.00"))
		self.assertEqual(high.premium, Decimal("40.00"))
		self.assertIn("were not applied", low.note)
		uneven = philhealth_premium(
			monthly_basic=500,
			premium_rate=4,
			income_floor=100,
			income_ceiling=1000,
			equal_sharing=False,
			employee_share_percent=40,
		)
		self.assertEqual(uneven.employee_share, Decimal("8.00"))
		self.assertEqual(uneven.employer_share, Decimal("12.00"))
		self.assertEqual(uneven.employee_share + uneven.employer_share, uneven.premium)
		with self.assertRaises(ValueError) as over:
			philhealth_premium(
				monthly_basic=500,
				premium_rate=4,
				income_floor=100,
				income_ceiling=1000,
				equal_sharing=False,
				employee_share_percent=101,
			)
		self.assertIn("cannot exceed 100", str(over.exception))
		whole = philhealth_premium(
			monthly_basic=500,
			premium_rate=4,
			income_floor=100,
			income_ceiling=1000,
			equal_sharing=False,
			employee_share_percent=100,
		)
		self.assertEqual(whole.employer_share, Decimal("0.00"))
		self.assertEqual(whole.employee_share, whole.premium)

	def test_philhealth_blank_rate_is_not_zero_and_the_month_is_booked_once(self) -> None:
		with self.assertRaises(ValueError) as raised:
			philhealth_premium(
				monthly_basic=500,
				premium_rate=None,
				income_floor=100,
				income_ceiling=1000,
			)
		self.assertIn("Official table missing", str(raised.exception))
		with self.assertRaises(ValueError):
			philhealth_premium(
				monthly_basic=500,
				premium_rate=4,
				income_floor=100,
				income_ceiling=1000,
				equal_sharing=False,
			)
		premium = philhealth_premium(
			monthly_basic=500,
			premium_rate=4,
			income_floor=100,
			income_ceiling=1000,
		)
		first = premium.on_cutoff(period_start=date(2026, 1, 1), period_end=date(2026, 1, 15))
		second = premium.on_cutoff(period_start=date(2026, 1, 16), period_end=date(2026, 1, 31))
		self.assertEqual(first.employee_share, Decimal("0.00"))
		self.assertEqual(first.employer_share, Decimal("0.00"))
		self.assertEqual(first.premium, Decimal("0.00"))
		self.assertEqual(first.premium + second.premium, premium.premium)
		self.assertEqual(first.employee_share + second.employee_share, premium.employee_share)
		self.assertEqual(first.employer_share + second.employer_share, premium.employer_share)

	def test_pagibig_band_and_cap_come_from_the_fields(self) -> None:
		common = dict(
			employee_rate_low=1,
			employee_rate_high=2,
			employer_rate=2,
			fund_salary_threshold=100,
			maximum_fund_salary=500,
		)
		below = pagibig_premium(fund_salary=80, **common)
		above = pagibig_premium(fund_salary=200, **common)
		capped = pagibig_premium(fund_salary=800, **common)
		self.assertEqual(below.employee_share, Decimal("0.80"))
		self.assertEqual(below.employer_share, Decimal("1.60"))
		self.assertEqual(above.base, Decimal("200.00"))
		self.assertEqual(above.employee_share, Decimal("4.00"))
		self.assertEqual(above.employer_share, Decimal("4.00"))
		self.assertEqual(capped.base, Decimal("500.00"))
		self.assertEqual(capped.employee_share, Decimal("10.00"))
		self.assertEqual(capped.employer_share, Decimal("10.00"))
		with self.assertRaises(ValueError) as raised:
			pagibig_premium(fund_salary=80, employee_rate_low=None, employee_rate_high=2, employer_rate=2, fund_salary_threshold=100, maximum_fund_salary=500)
		self.assertIn("Official table missing", str(raised.exception))

	def test_half_statutory_split_is_not_calculated(self) -> None:
		with self.assertRaises(NotImplementedError):
			sss_shares_for_cutoff(
				1,
				[],
				period_start=date(2026, 1, 1),
				period_end=date(2026, 1, 15),
				timing="50/50",
			)


class WithholdingTests(unittest.TestCase):
	def test_frequency_table_is_one_row_and_is_not_stacked_on_the_slab(self) -> None:
		rows = [
			{
				"compensation_from": 0,
				"compensation_to": 99,
				"fixed_tax": 0,
				"percent_of_excess": 0,
				"excess_over": 0,
			},
			{
				"compensation_from": 100,
				"compensation_to": None,
				"fixed_tax": 0,
				"percent_of_excess": 10,
				"excess_over": 100,
			},
		]
		self.assertEqual(frequency_withholding(150, rows, frequency="Semi-monthly"), Decimal("5.00"))
		reloaded = [
			{
				"compensation_from": 100,
				"compensation_to": 0,
				"fixed_tax": 0,
				"percent_of_excess": 10,
				"excess_over": 100,
			}
		]
		self.assertEqual(frequency_withholding(150, reloaded, frequency="Monthly"), Decimal("5.00"))
		flat = [
			{
				"compensation_from": 0,
				"compensation_to": None,
				"fixed_tax": 7,
				"percent_of_excess": 0,
				"excess_over": 0,
			}
		]
		self.assertEqual(frequency_withholding(80, flat, frequency="Daily"), Decimal("7.00"))
		self.assertEqual(
			compensation_tax(method=TAX_METHOD_SLAB, taxable_income=80, brackets=[Bracket(0, None, 10)]),
			Decimal("8.00"),
		)
		self.assertEqual(
			compensation_tax(
				method=TAX_METHOD_FREQUENCY,
				taxable_income=80,
				frequency="Weekly",
				frequency_rows=flat,
			),
			Decimal("7.00"),
		)
		with self.assertRaises(ValueError) as stacked:
			compensation_tax(
				method=TAX_METHOD_SLAB,
				taxable_income=80,
				brackets=[Bracket(0, None, 10)],
				frequency_rows=flat,
			)
		self.assertIn("does not also apply", str(stacked.exception))
		with self.assertRaises(ValueError) as empty:
			frequency_withholding(80, [], frequency="Monthly")
		self.assertIn("Official table missing", str(empty.exception))

	def test_previous_employer_defaults_to_the_taxable_line(self) -> None:
		brackets = [Bracket(0, None, 10)]
		taxable_basis = december_annualization(
			taxable_earnings=0,
			employee_statutory=0,
			brackets=brackets,
			previous_employer_compensation=1000,
			previous_employer_gross=9000,
		)
		gross_basis = december_annualization(
			taxable_earnings=0,
			employee_statutory=0,
			brackets=brackets,
			previous_employer_compensation=1000,
			previous_employer_gross=9000,
			prior_employer_amount_basis=PRIOR_GROSS,
		)
		self.assertEqual(taxable_basis.annual_taxable_compensation, Decimal("1000.00"))
		self.assertEqual(gross_basis.annual_taxable_compensation, Decimal("9000.00"))
		self.assertIn("2316 taxable line", taxable_basis.note)
		self.assertEqual(resolve_prior_employer(taxable_line=1000, gross=9000), Decimal("1000"))
		with self.assertRaises(ValueError):
			resolve_prior_employer(taxable_line=None, gross=9000, basis=PRIOR_TAXABLE)
		with self.assertRaises(ValueError):
			resolve_prior_employer(taxable_line=1000, gross=None, basis=PRIOR_GROSS)
		omitted = FilingRow(
			employee_name="Ana",
			taxable_compensation=10,
			previous_employer_compensation=1000,
			prior_employer_amount_basis=PRIOR_GROSS,
		)
		self.assertIsNone(omitted.previous_employer_gross)
		with self.assertRaises(ValueError) as blank_gross:
			bir_2316([omitted], employer_tin="999", employer_name="Co", year=2026)
		self.assertIn("Gross previous-employer", str(blank_gross.exception))
		explicit_zero = FilingRow(
			employee_name="Ana",
			taxable_compensation=10,
			previous_employer_compensation=1000,
			previous_employer_gross=0,
			prior_employer_amount_basis=PRIOR_GROSS,
		)
		zero_file = bir_2316([explicit_zero], employer_tin="999", employer_name="Co", year=2026)
		self.assertEqual(zero_file.rows[0]["previous_employer_amount_used"], "0.00")
		taxable_file = bir_2316(
			[
				FilingRow(
					employee_name="Ana",
					taxable_compensation=10,
					previous_employer_compensation=1000,
				)
			],
			employer_tin="999",
			employer_name="Co",
			year=2026,
		)
		self.assertEqual(taxable_file.rows[0]["previous_employer_amount_used"], "1000.00")
		self.assertEqual(taxable_file.rows[0]["previous_employer_gross_compensation"], "")
		no_prior = FilingRow(
			employee_name="Bea",
			taxable_compensation=10,
			prior_employer_amount_basis=PRIOR_GROSS,
		)
		no_prior_file = bir_2316([no_prior], employer_tin="999", employer_name="Co", year=2026)
		self.assertEqual(no_prior_file.rows[0]["previous_employer_amount_used"], "0.00")
		self.assertEqual(no_prior_file.rows[0]["previous_employer_gross_compensation"], "")
		tin_only = FilingRow(
			employee_name="Dan",
			previous_employer_tin="123456789",
			prior_employer_amount_basis=PRIOR_GROSS,
		)
		with self.assertRaises(ValueError) as tin_blank:
			bir_2316([no_prior, tin_only], employer_tin="999", employer_name="Co", year=2026)
		self.assertIn("Gross previous-employer", str(tin_blank.exception))
		invalid_basis = FilingRow(
			employee_name="Bea",
			taxable_compensation=10,
			prior_employer_amount_basis="not a basis",
		)
		with self.assertRaises(ValueError) as bad_basis:
			bir_2316([invalid_basis], employer_tin="999", employer_name="Co", year=2026)
		self.assertIn("2316 taxable line or gross compensation", str(bad_basis.exception))
		negative_line = FilingRow(
			employee_name="Bea",
			previous_employer_compensation=-1,
		)
		with self.assertRaises(ValueError) as negative:
			bir_2316([negative_line], employer_tin="999", employer_name="Co", year=2026)
		self.assertIn("cannot be negative", str(negative.exception))
		negative_gross = FilingRow(
			employee_name="Bea",
			previous_employer_gross=-1,
		)
		with self.assertRaises(ValueError) as negative_amount:
			bir_2316([negative_gross], employer_tin="999", employer_name="Co", year=2026)
		self.assertIn("cannot be negative", str(negative_amount.exception))

	def test_tax_agent_signoff_is_a_control(self) -> None:
		unsigned = TaxAgentSignoff(None, None, False, TAX_METHOD_SLAB)
		with self.assertRaises(TaxAgentSignoffMissing) as raised:
			require_tax_agent_signoff(unsigned)
		self.assertIn("outside this check", str(raised.exception))
		signed = TaxAgentSignoff("A. Cruz", date(2026, 12, 1), True, TAX_METHOD_SLAB)
		amount = go_live_withholding(
			signed,
			method=TAX_METHOD_SLAB,
			taxable_income=80,
			brackets=[Bracket(0, None, 10)],
		)
		self.assertEqual(amount, Decimal("8.00"))
		with self.assertRaises(TaxAgentSignoffMissing):
			go_live_withholding(
				signed,
				method=TAX_METHOD_FREQUENCY,
				taxable_income=80,
				frequency="Daily",
				frequency_rows=[
					{
						"compensation_from": 0,
						"compensation_to": None,
						"fixed_tax": 1,
						"percent_of_excess": 0,
						"excess_over": 0,
					}
				],
			)


class DeMinimisAndLeaveTests(unittest.TestCase):
	def test_blank_ceiling_and_basket_are_not_zero(self) -> None:
		with self.assertRaises(ValueError) as raised:
			split_de_minimis(amount=10, ceiling=None)
		self.assertIn("Official table missing", str(raised.exception))
		within, excess = split_de_minimis(amount=10, ceiling=0)
		self.assertEqual(within, Decimal("0"))
		self.assertEqual(excess, Decimal("10"))
		with self.assertRaises(ValueError):
			classify_de_minimis(amount=25, ceiling=10, basket=None)
		split = classify_de_minimis(amount=25, ceiling=10, basket=10)
		self.assertEqual(split.within_ceiling, Decimal("10.00"))
		self.assertEqual(split.excess, Decimal("15.00"))
		self.assertEqual(split.excess_inside_basket, Decimal("10.00"))
		self.assertEqual(split.taxable, Decimal("5.00"))
		self.assertEqual(
			overtime_meal_ceiling(percent_of_regional_minimum=10, daily_minimum_basic=50),
			Decimal("5.00"),
		)
		with self.assertRaises(ValueError):
			overtime_meal_ceiling(percent_of_regional_minimum=None, daily_minimum_basic=50)

	def test_proportionate_sil_is_an_accrual_option(self) -> None:
		self.assertEqual(
			accrued_service_incentive_leave(completed_service_days=364),
			Decimal("0"),
		)
		self.assertEqual(
			accrued_service_incentive_leave(completed_service_days=365, unused_prior_year_days=5),
			Decimal("5"),
		)
		self.assertEqual(
			accrued_service_incentive_leave(
				completed_service_days=400,
				unused_prior_year_days=2,
				on_separation=True,
			),
			Decimal("7"),
		)
		self.assertEqual(
			accrued_service_incentive_leave(
				accrual=SIL_PROPORTIONATE,
				completed_service_days=100,
				months_in_year=6,
			),
			Decimal("0"),
		)
		self.assertEqual(
			accrued_service_incentive_leave(
				accrual=SIL_PROPORTIONATE,
				completed_service_days=100,
				months_in_year=6,
				on_separation=True,
			),
			Decimal("2.5"),
		)
		self.assertEqual(
			accrued_service_incentive_leave(
				accrual=SIL_PROPORTIONATE,
				completed_service_days=400,
				months_in_year=6,
				unused_prior_year_days=1,
				on_separation=True,
			),
			Decimal("3.5"),
		)
		with self.assertRaises(ValueError):
			accrued_service_incentive_leave(
				accrual=SIL_PROPORTIONATE,
				completed_service_days=400,
				months_in_year=13,
				on_separation=True,
			)


class LayoutAndChoiceTests(unittest.TestCase):
	def test_shipped_dat_and_2316_coordinates_wait_for_the_employer(self) -> None:
		alphalist = shipped_layout("alphalist_1604c.json")
		form = shipped_layout("bir_form_2316.json")
		self.assertEqual(alphalist["issuance_ref"], "RMC No. 25-2024 Annex A")
		self.assertIn("61-2024", alphalist["citation"])
		self.assertIn("not in this file", alphalist["citation"])
		header = alphalist["records"]["header"]
		self.assertEqual(header[0]["literal"], "H1604C")
		self.assertEqual(header[0]["width"], 6)
		schedule_1 = alphalist["records"]["schedule_1_detail"]
		schedule_2 = alphalist["records"]["schedule_2_detail"]
		self.assertEqual(len(schedule_1), 49)
		self.assertEqual(len(schedule_2), 59)
		self.assertEqual(schedule_1[0]["literal"], "D1")
		self.assertEqual(schedule_2[0]["literal"], "D2")
		gross_1 = next(item for item in schedule_1 if item["name"] == "GROSS_COMP_INCOME")
		gross_2 = next(item for item in schedule_2 if item["name"] == "GROSS_COMP_INCOME")
		self.assertEqual(gross_1["width"], 14)
		self.assertEqual(gross_1["format"], "9(11).99")
		self.assertEqual(gross_2["width"], 14)
		self.assertEqual(gross_2["format"], "9(11).00")
		self.assertTrue(all(item["width"] for item in schedule_1))
		header_line = emit_alphalist_dat(
			alphalist,
			[
				{
					"record": "header",
					"TIN": "123456789",
					"BRANCH_CODE": "0001",
					"RETRN_PERIOD": "12/31/2025",
				}
			],
		)
		self.assertEqual(header_line, "H1604C123456789000112/31/2025\r\n")
		self.assertEqual(form["encs"], "September 2021 (ENCS)")
		self.assertTrue(all(item["x"] is None and item["page"] is None for item in form["items"]))
		with self.assertRaises(LayoutIncomplete):
			require_2316_coordinates(form)
		ready = {
			"issuance_ref": "TEST-LAYOUT",
			"newline": "\n",
			"fields": [
				{"name": "TIN", "source": "employee_tin", "width": 4, "kind": "text", "required": True},
				{
					"name": "TAX",
					"source": "tax_withheld",
					"width": 8,
					"kind": "money",
					"format": "decimal-2",
					"required": True,
				},
			],
		}
		text = emit_alphalist_dat(
			ready,
			[
				{
					"schedule_id": "as_of_31_december_no_previous_employer",
					"employee_tin": "1234",
					"tax_withheld": Decimal("10"),
				}
			],
			schedule_numbers={"as_of_31_december_no_previous_employer": "1"},
		)
		self.assertEqual(text, "1234   10.00\n")
		payload = {key: 0 for key in _NONTAX + _TAXABLE}
		payload.update(
			{
				"has_previous_employer": True,
				"previous_employer_taxable": 100,
				"previous_employer_gross": 400,
				"tax_basic": 80,
				"tax_withheld_present": 5,
				"tax_withheld_previous": 1,
			}
		)
		mapped = {item["item"]: item["value"] for item in map_form_2316(payload, form)}
		self.assertEqual(mapped["22"], Decimal("100"))
		self.assertEqual(mapped["39"], Decimal("80"))
		self.assertEqual(mapped["50"], Decimal("0.00"))
		self.assertEqual(mapped["52"], Decimal("80.00"))
		self.assertEqual(mapped["23"], Decimal("180.00"))
		self.assertIsNone(mapped["44"])
		filled = {
			"items": [
				{"item": "1", "label": "Year", "source": "calendar_year", "page": 1, "x": 10, "y": 20}
			]
		}
		require_2316_coordinates(filled)

	def test_named_bank_needs_a_caller_supplied_layout(self) -> None:
		with self.assertRaises(LayoutIncomplete) as raised:
			render_bank_layout("BDO", [], layout=None, batch_reference="BATCH")
		self.assertIn("generic CSV", str(raised.exception))
		self.assertNotIn("H2H", str(raised.exception))
		rendered = render_bank_layout(
			"Example Bank",
			[],
			layout={"bank_name": "Example Bank", "columns": ["account_number", "amount"]},
			batch_reference="BATCH",
		)
		self.assertEqual(list(rendered.rows), [])
		self.assertTrue(rendered.tie_out_ok)
		self.assertIn("account_number", rendered.text)
		checked = render_bank_layout(
			"Example Bank",
			[
				FilingRow(employee_name="No Account", net_pay=500),
				FilingRow(employee_name="", account_number="8", account_name="", net_pay=5),
				FilingRow(
					employee_name="Neg",
					bank_name="Example Bank",
					account_number="9",
					account_name="Neg",
					net_pay=-1,
				),
				FilingRow(
					employee_name="Ana",
					account_number="001",
					net_pay=20,
				),
			],
			layout={"bank_name": "Example Bank", "columns": ["account_number", "amount"]},
			batch_reference="BATCH",
		)
		self.assertFalse(checked.tie_out_ok)
		self.assertEqual(len(checked.rows), 1)
		self.assertEqual(checked.rows[0]["account_number"], "001")
		self.assertEqual(checked.rows[0]["amount"], "20.00")
		self.assertTrue(any("account number" in item for item in checked.blocked))
		self.assertTrue(any("account name" in item for item in checked.blocked))
		self.assertFalse(any("bank name" in item for item in checked.blocked))
		self.assertTrue(any("negative net pay" in item for item in checked.blocked))
		self.assertNotIn("\n9,", checked.text)
		named = render_bank_layout(
			"Example Bank",
			[
				FilingRow(employee_name="No Bank", account_number="002", net_pay=15),
				FilingRow(
					employee_name="With Bank",
					bank_name="Example Bank",
					account_number="003",
					net_pay=16,
				),
			],
			layout={"bank_name": "Example Bank", "columns": ["bank_name", "account_number", "amount"]},
			batch_reference="BATCH",
		)
		self.assertFalse(named.tie_out_ok)
		self.assertEqual(len(named.rows), 1)
		self.assertEqual(named.rows[0]["bank_name"], "Example Bank")
		self.assertTrue(any("bank name" in item for item in named.blocked))
		name = alphalist_filename(
			{"file_name_confirmed": True},
			tin="123-456-789",
			branch_code="1",
			return_period="122024",
		)
		self.assertEqual(name, "12345678900011220241604C.DAT")
		with self.assertRaises(ValueError):
			alphalist_filename(
				{"file_name_confirmed": True},
				tin="123-456-789-0000",
				branch_code="0000",
				return_period="122024",
			)

	def test_package_defaults_cover_the_open_choices(self) -> None:
		defaults = package_defaults()
		self.assertEqual(defaults["sil_accrual"], "Anniversary grant")
		self.assertEqual(defaults["prior_employer_amount_basis"], PRIOR_TAXABLE)
		self.assertEqual(defaults["o12_tax_method"], TAX_METHOD_SLAB)
		self.assertFalse(defaults["sss_compensation_includes_ot"])
		self.assertFalse(defaults["tax_agent_accepted"])
		self.assertIsNone(defaults["o6_payroll_input"])
		self.assertIsNone(defaults["o9_sil_vehicle"])
		self.assertEqual(defaults["o16_loan_shortfall_order"], LOAN_SHORTFALL_ORDER)
		self.assertIn("Other deductions", LOAN_SHORTFALL_ORDER)
		self.assertLess(
			LOAN_SHORTFALL_ORDER.index("company loan"),
			LOAN_SHORTFALL_ORDER.index("Pag-IBIG"),
		)
		self.assertLess(
			LOAN_SHORTFALL_ORDER.index("Pag-IBIG"),
			LOAN_SHORTFALL_ORDER.index("SSS"),
		)
		self.assertEqual(defaults["o1_first_pay_day"], 20)
		self.assertEqual(defaults["o1_second_pay_day"], 5)
		self.assertTrue(defaults["holiday_pay_covered"])
		with self.assertRaises(KeyError):
			merged_choices({"not-a-choice": True})
		with self.assertRaises(ChoiceRequired):
			require_payroll_input(None)
		self.assertEqual(require_payroll_input("Attendance"), "Attendance")
		with self.assertRaises(ChoiceRequired):
			require_sil_vehicle("")
		self.assertEqual(require_sil_vehicle("SIL stands alone"), "SIL stands alone")


if __name__ == "__main__":
	unittest.main()
