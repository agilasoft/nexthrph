"""Site-free tests for the Philippine payroll calculators.

Peso figures in this file are synthetic. They are not an SSS, PhilHealth,
Pag-IBIG, or BIR table.
"""

from __future__ import annotations

import os
import unittest
from datetime import date, datetime
from decimal import Decimal

from nexthrph import gaps
from nexthrph.filings import FilingRow, bank_advice, bir_1601c_support, bir_alphalist, pagibig_mcrf, philhealth_rf1, sss_collection_list
from nexthrph.net_pay import cap_negative_net_pay
from nexthrph.premium import DayFact, night_hours_from_intervals, price_dole_premium_matrix, regular_holiday_unworked_eligible
from nexthrph.readings import READINGS
from nexthrph.separation import retirement_pay, separation_pay
from nexthrph.slip_controls import apply_slip_controls
from nexthrph.sss_lookup import SSSRow, compensation_for_msc, lookup_sss_shares, sss_shares_for_cutoff
from nexthrph.tax import Bracket, adjust_tax_base, december_annualization
from nexthrph.thirteenth import EarningLine, SlipSlice, basket_utilization, thirteenth_month_pay

D = Decimal("1200")
H = Decimal("150")
BRACKETS = [
	Bracket(0, 1000, 0),
	Bracket(1000, 5000, 10),
	Bracket(5000, None, 20),
]
SSS_ROWS = [
	SSSRow(0, 1000, 1000, 40, 80, 10),
	SSSRow(1000.01, 2000, 1500, 70, 140, 10, 5, 15),
]


def _premium(**kwargs):
	base = dict(
		pay_basis="Monthly-paid",
		monthly_basic=Decimal("36500"),
		eemr_factor=365,
		labor_standards_class="Covered",
	)
	base.update(kwargs)
	return price_dole_premium_matrix(**base)


class PremiumTests(unittest.TestCase):
	def test_ordinary_overtime_uses_the_full_multiple(self) -> None:
		result = _premium(day_kind="ordinary", hours_worked=10)
		self.assertEqual(result.amount("OT_ORD"), Decimal("375.00"))
		self.assertEqual(set(result.components), {"OT_ORD"})
		self.assertIn("OT_HOURS_IN_BASIC", result.readings)
		self.assertEqual(result.daily_rate, D)

	def test_overtime_extra_slice_is_the_other_reading(self) -> None:
		result = _premium(day_kind="ordinary", hours_worked=10, overtime_hours_in_basic=True)
		self.assertEqual(result.amount("OT_ORD"), Decimal("75.00"))

	def test_regular_holiday_overtime_matches_the_full_handbook_rate(self) -> None:
		result = _premium(day_kind="regular_holiday", hours_worked=10)
		self.assertEqual(result.amount("PREM_RH"), D)
		self.assertEqual(result.amount("OT_RH"), Decimal("780.00"))
		self.assertEqual(result.amount("HOL_UNW"), Decimal("0"))
		extra_only = _premium(day_kind="regular_holiday", hours_worked=10, overtime_hours_in_basic=True)
		self.assertEqual(extra_only.amount("OT_RH"), Decimal("180.00"))

	def test_holiday_rest_day_night_shift(self) -> None:
		result = _premium(
			day_kind="regular_holiday_rest_day",
			hours_worked=8,
			night_ordinary_hours=8,
		)
		self.assertEqual(result.amount("PREM_RH"), Decimal("1920.00"))
		self.assertEqual(result.amount("ND"), Decimal("312.00"))
		self.assertIn("RH_REST_ON_PREM_RH", result.readings)

	def test_special_day_worked_and_unworked(self) -> None:
		worked = _premium(day_kind="special_non_working", hours_worked=8)
		self.assertEqual(worked.amount("PREM_SND"), Decimal("360.00"))
		unworked = _premium(day_kind="special_non_working", hours_worked=0)
		self.assertEqual(unworked.components, {})
		self.assertIn("UNWORKED_SPECIAL_IS_UNPAID", unworked.readings)
		monthly_policy = _premium(day_kind="special_non_working", hours_worked=0, pay_unworked_special=True)
		self.assertEqual(monthly_policy.policy_unworked_special, Decimal("0"))

	def test_daily_paid_unworked_holiday_follows_the_preceding_day(self) -> None:
		eligible = price_dole_premium_matrix(
			pay_basis="Daily-paid",
			daily_rate=D,
			day_kind="regular_holiday",
			hours_worked=0,
			preceding_workday_paid=True,
		)
		absent = price_dole_premium_matrix(
			pay_basis="Daily-paid",
			daily_rate=D,
			day_kind="regular_holiday",
			hours_worked=0,
			preceding_workday_paid=False,
		)
		monthly = _premium(day_kind="regular_holiday", hours_worked=0)
		self.assertEqual(eligible.amount("HOL_UNW"), D)
		self.assertEqual(absent.components, {})
		self.assertEqual(monthly.amount("HOL_UNW"), Decimal("0"))
		self.assertIn("MONTHLY_BASIC_KEEPS_UNWORKED_HOLIDAY", monthly.readings)

	def test_successive_regular_holidays(self) -> None:
		ordinary = "ordinary"
		regular = "regular_holiday"
		absent_both = regular_holiday_unworked_eligible(
			[
				DayFact(ordinary, worked=False),
				DayFact(regular, worked=False),
				DayFact(regular, worked=False),
			]
		)
		worked_first = regular_holiday_unworked_eligible(
			[
				DayFact(ordinary, worked=False),
				DayFact(regular, worked=True),
				DayFact(regular, worked=False),
			]
		)
		present_before = regular_holiday_unworked_eligible(
			[
				DayFact(ordinary, worked=True),
				DayFact(regular, worked=False),
				DayFact(regular, worked=False),
			]
		)
		rest_day_between = regular_holiday_unworked_eligible(
			[
				DayFact(ordinary, worked=True),
				DayFact("rest_day", worked=False),
				DayFact(regular, worked=False),
			]
		)
		self.assertFalse(absent_both)
		self.assertTrue(worked_first)
		self.assertTrue(present_before)
		self.assertTrue(rest_day_between)

	def test_rest_day_holiday_stays_inside_the_successive_walk(self) -> None:
		ordinary = "ordinary"
		rest_holiday = "regular_holiday_rest_day"
		regular = "regular_holiday"
		self.assertTrue(
			regular_holiday_unworked_eligible(
				[
					DayFact(ordinary, worked=True),
					DayFact(rest_holiday, worked=False),
				]
			)
		)
		self.assertTrue(
			regular_holiday_unworked_eligible(
				[
					DayFact(ordinary, worked=True),
					DayFact(rest_holiday, worked=False),
					DayFact(regular, worked=False),
				]
			)
		)
		self.assertTrue(
			regular_holiday_unworked_eligible(
				[
					DayFact(ordinary, paid_leave=True),
					DayFact("double_regular_holiday_rest_day", worked=False),
				]
			)
		)
		self.assertFalse(
			regular_holiday_unworked_eligible(
				[
					DayFact(ordinary, worked=False),
					DayFact(rest_holiday, worked=False),
					DayFact(regular, worked=False),
				]
			)
		)
		self.assertTrue(
			regular_holiday_unworked_eligible(
				[
					DayFact(ordinary, worked=False),
					DayFact(rest_holiday, worked=True),
					DayFact(regular, worked=False),
				]
			)
		)
		priced = price_dole_premium_matrix(
			pay_basis="Daily-paid",
			daily_rate=D,
			day_kind="regular_holiday_rest_day",
			hours_worked=0,
			attendance=[
				DayFact(ordinary, worked=True),
				DayFact(rest_holiday, worked=False),
			],
		)
		self.assertEqual(priced.amount("HOL_UNW"), D)

	def test_partial_night_window_excludes_a_shift_that_ends_at_22(self) -> None:
		day = datetime(2026, 4, 9, 14, 0)
		ends_at_ten = night_hours_from_intervals([(day, day.replace(hour=22))])
		self.assertEqual(ends_at_ten.night_ordinary_hours, Decimal(0))
		self.assertEqual(ends_at_ten.night_overtime_hours, Decimal(0))
		into_the_night = night_hours_from_intervals([(day, datetime(2026, 4, 10, 0, 30))])
		self.assertEqual(into_the_night.night_ordinary_hours, Decimal(0))
		self.assertEqual(into_the_night.night_overtime_hours, Decimal("2.5"))
		priced = _premium(
			day_kind="ordinary",
			worked_intervals=[(day, datetime(2026, 4, 10, 0, 30))],
		)
		self.assertEqual(priced.amount("OT_ORD"), Decimal("468.75"))
		self.assertEqual(priced.amount("ND"), Decimal("46.88"))

	def test_unpaid_meal_inside_the_night_window_is_not_paid(self) -> None:
		split = night_hours_from_intervals(
			[(datetime(2026, 4, 9, 20, 0), datetime(2026, 4, 10, 5, 0))],
			[(datetime(2026, 4, 10, 0, 0), datetime(2026, 4, 10, 1, 0))],
		)
		self.assertEqual(split.worked_hours, Decimal(8))
		self.assertEqual(split.night_ordinary_hours, Decimal(6))
		self.assertEqual(split.night_overtime_hours, Decimal(0))

	def test_exempt_class_and_small_establishment_flags(self) -> None:
		exempt = _premium(day_kind="regular_holiday", hours_worked=8, labor_standards_class="Field personnel")
		self.assertEqual(exempt.components, {})
		with self.assertRaises(ValueError):
			_premium(day_kind="ordinary", hours_worked=2, labor_standards_class="")
		excluded = _premium(
			day_kind="regular_holiday_rest_day",
			hours_worked=8,
			holiday_pay_covered=False,
		)
		self.assertEqual(excluded.amount("PREM_RD"), Decimal("360.00"))
		self.assertEqual(excluded.amount("PREM_RH"), Decimal("0"))
		self.assertIn("HOLIDAY_EXCLUSION_KEEPS_REST_DAY", excluded.readings)
		no_night = _premium(
			day_kind="ordinary",
			hours_worked=8,
			night_ordinary_hours=8,
			nd_covered=False,
		)
		self.assertEqual(no_night.amount("ND"), Decimal("0"))

	def test_mwe_uses_the_untaxed_component(self) -> None:
		result = _premium(day_kind="ordinary", hours_worked=10, is_mwe=True)
		self.assertEqual(result.amount("OT_ORD_MWE"), Decimal("375.00"))
		self.assertEqual(result.amount("OT_ORD"), Decimal("0"))

	def test_double_regular_holiday_worked_and_unworked(self) -> None:
		worked = _premium(day_kind="double_regular_holiday", hours_worked=8)
		self.assertEqual(worked.amount("HOL_DBL"), Decimal("2400.00"))
		unworked = _premium(
			day_kind="double_regular_holiday",
			hours_worked=0,
			preceding_workday_paid=True,
		)
		self.assertEqual(unworked.amount("HOL_DBL"), D)
		daily = price_dole_premium_matrix(
			pay_basis="Daily-paid",
			daily_rate=D,
			day_kind="double_regular_holiday",
			hours_worked=0,
			preceding_workday_paid=True,
		)
		self.assertEqual(daily.amount("HOL_UNW"), D)
		self.assertEqual(daily.amount("HOL_DBL"), D)


class SeparationTests(unittest.TestCase):
	def test_redundancy_rounds_six_months_up_and_has_a_one_month_floor(self) -> None:
		full = separation_pay(
			ground="Redundancy",
			date_of_joining=date(2020, 1, 1),
			separation_date=date(2022, 7, 1),
			monthly_basic=20000,
			regular_allowances=5000,
			cola=1000,
		)
		self.assertEqual(full.credited_years, 3)
		self.assertEqual(full.amount, Decimal("78000.00"))
		self.assertEqual(full.component, "SEP_PAY")
		self.assertFalse(full.tax_applicable)
		short = separation_pay(
			ground="Redundancy",
			date_of_joining=date(2024, 1, 1),
			separation_date=date(2024, 4, 1),
			monthly_basic=20000,
		)
		self.assertEqual(short.credited_years, 0)
		self.assertEqual(short.amount, Decimal("20000.00"))

	def test_retrenchment_is_half_a_month_not_22_5_days(self) -> None:
		result = separation_pay(
			ground="Retrenchment",
			date_of_joining=date(2020, 1, 1),
			separation_date=date(2023, 1, 1),
			monthly_basic=20000,
		)
		self.assertEqual(result.credited_years, 3)
		self.assertEqual(result.amount, Decimal("30000.00"))
		self.assertIn("SEPARATION_HALF_MONTH_IS_NOT_22_5", result.readings)

	def test_closure_serious_losses_resignation_and_just_cause(self) -> None:
		losses = separation_pay(
			ground="Closure or cessation",
			date_of_joining=date(2020, 1, 1),
			separation_date=date(2022, 1, 1),
			monthly_basic=20000,
			closure_due_to_serious_losses=True,
		)
		self.assertEqual(losses.amount, Decimal("0"))
		resigned = separation_pay(
			ground="Resignation",
			date_of_joining=date(2020, 1, 1),
			separation_date=date(2022, 1, 1),
			monthly_basic=20000,
		)
		self.assertIsNone(resigned.component)
		policy = separation_pay(
			ground="Resignation",
			date_of_joining=date(2020, 1, 1),
			separation_date=date(2022, 1, 1),
			monthly_basic=20000,
			policy_amount=5000,
		)
		self.assertEqual(policy.component, "SEP_TX")
		self.assertTrue(policy.tax_applicable)
		with self.assertRaises(ValueError):
			separation_pay(
				ground="Just cause",
				date_of_joining=date(2020, 1, 1),
				separation_date=date(2022, 1, 1),
				monthly_basic=20000,
				policy_amount=1,
			)

	def test_death_is_excluded_only_when_a_policy_amount_is_passed(self) -> None:
		empty = separation_pay(
			ground="Death",
			date_of_joining=date(2020, 1, 1),
			separation_date=date(2022, 1, 1),
			monthly_basic=20000,
		)
		paid = separation_pay(
			ground="Death",
			date_of_joining=date(2020, 1, 1),
			separation_date=date(2022, 1, 1),
			monthly_basic=20000,
			policy_amount=8000,
		)
		self.assertEqual(empty.amount, Decimal("0"))
		self.assertEqual(paid.component, "SEP_PAY")
		self.assertFalse(paid.tax_applicable)

	def test_retirement_uses_22_5_days_and_the_age_tests(self) -> None:
		paid = retirement_pay(
			date_of_joining=date(2016, 1, 1),
			retirement_date=date(2026, 1, 1),
			monthly_basic=Decimal("36500"),
			date_of_birth=date(1966, 1, 1),
		)
		self.assertEqual(paid.credited_years, 10)
		self.assertEqual(paid.amount, Decimal("270000.00"))
		self.assertEqual(paid.component, "RET_PAY")
		self.assertTrue(paid.eligible)
		young = retirement_pay(
			date_of_joining=date(2016, 1, 1),
			retirement_date=date(2026, 1, 1),
			monthly_basic=Decimal("36500"),
			date_of_birth=date(1970, 1, 1),
		)
		self.assertEqual(young.amount, Decimal("0"))
		self.assertEqual(young.formula_amount, Decimal("270000.00"))
		rounded_up = retirement_pay(
			date_of_joining=date(2020, 1, 1),
			retirement_date=date(2024, 7, 1),
			monthly_basic=Decimal("36500"),
			date_of_birth=date(1960, 1, 1),
		)
		self.assertEqual(rounded_up.credited_years, 5)
		self.assertTrue(rounded_up.eligible)
		self.assertIn("RETIREMENT_SERVICE_FRACTION", rounded_up.readings)


class ThirteenthMonthTests(unittest.TestCase):
	def _slips(self, basic: str = "12000", extra: tuple[EarningLine, ...] = ()) -> list[SlipSlice]:
		return [
			SlipSlice(
				start=date(2026, month, 1),
				end=date(2026, month, 28),
				submitted=True,
				earnings=(EarningLine("BASIC", basic, tax_applicable=True),) + extra,
			)
			for month in range(1, 13)
		]

	def test_one_twelfth_excludes_overtime_and_splits_the_basket(self) -> None:
		slips = self._slips(extra=(EarningLine("OT_ORD", "500"), EarningLine("COLA", "1000")))
		result = thirteenth_month_pay(
			slips,
			rank_for_13th="Rank-and-file",
			year=2026,
			basket_amount=1000,
			other_benefits_in_basket=200,
		)
		self.assertEqual(result.basic_earned, Decimal("144000.00"))
		self.assertEqual(result.thirteenth_due, Decimal("12000.00"))
		self.assertEqual(result.th13, Decimal("800.00"))
		self.assertEqual(result.th13_tx, Decimal("11200.00"))
		self.assertIn("COLA_NOT_IN_THIRTEENTH", result.readings)

	def test_blank_basket_is_not_assumed(self) -> None:
		result = thirteenth_month_pay(
			self._slips(),
			rank_for_13th="Rank-and-file",
			year=2026,
		)
		self.assertEqual(result.thirteenth_due, Decimal("12000.00"))
		self.assertIsNone(result.th13)
		self.assertIsNone(result.th13_tx)
		self.assertIn("BASKET_NOT_ASSUMED", result.readings)

	def test_installment_reconciles_and_managerial_is_zero(self) -> None:
		slips = self._slips()
		slips.append(
			SlipSlice(
				start=date(2026, 5, 1),
				end=date(2026, 5, 15),
				submitted=True,
				earnings=(EarningLine("TH13", "5000"),),
			)
		)
		result = thirteenth_month_pay(
			slips,
			rank_for_13th="Rank-and-file",
			year=2026,
			basket_amount=1000,
			other_benefits_in_basket=200,
		)
		self.assertEqual(result.tranche, Decimal("7000.00"))
		self.assertEqual(result.th13, Decimal("0.00"))
		self.assertEqual(result.th13_tx, Decimal("7000.00"))
		manager = thirteenth_month_pay(slips, rank_for_13th="Managerial", year=2026, basket_amount=1000)
		self.assertEqual(manager.thirteenth_due, Decimal("0"))
		drafts = [
			SlipSlice(date(2026, 1, 1), date(2026, 1, 31), False, (EarningLine("BASIC", "12000"),))
		]
		ignored = thirteenth_month_pay(drafts, rank_for_13th="Rank-and-file", year=2026, basket_amount=1000)
		self.assertEqual(ignored.basic_earned, Decimal("0"))

	def test_outside_installment_consumes_the_exclusion_basket(self) -> None:
		slips = [
			SlipSlice(
				start=date(2026, 1, 1),
				end=date(2026, 12, 31),
				submitted=True,
				earnings=(EarningLine("BASIC", "24000", tax_applicable=True),),
			)
		]
		result = thirteenth_month_pay(
			slips,
			rank_for_13th="Rank-and-file",
			year=2026,
			basket_amount=1000,
			additional_installments=800,
		)
		self.assertEqual(result.thirteenth_due, Decimal("2000.00"))
		self.assertEqual(result.already_paid, Decimal("800.00"))
		self.assertEqual(result.tranche, Decimal("1200.00"))
		self.assertEqual(result.th13, Decimal("200.00"))
		self.assertEqual(result.th13_tx, Decimal("1000.00"))
		blank = thirteenth_month_pay(
			slips,
			rank_for_13th="Rank-and-file",
			year=2026,
			additional_installments=800,
		)
		self.assertIsNone(blank.th13)
		self.assertIsNone(blank.th13_tx)
		self.assertEqual(blank.tranche, Decimal("1200.00"))

	def test_under_one_month_is_not_covered(self) -> None:
		result = thirteenth_month_pay(
			self._slips(),
			rank_for_13th="Rank-and-file",
			year=2026,
			basket_amount=1000,
			service_start=date(2026, 12, 1),
			service_end=date(2026, 12, 10),
		)
		self.assertEqual(result.thirteenth_due, Decimal("0"))

	def test_basket_row_leaves_a_blank_basket_blank(self) -> None:
		blank = basket_utilization(
			employee="A",
			thirteenth_nontaxable=100,
			thirteenth_taxable=50,
			other_benefits=25,
		)
		self.assertIsNone(blank.remainder)
		filled = basket_utilization(
			employee="A",
			thirteenth_nontaxable=100,
			thirteenth_taxable=50,
			other_benefits=25,
			basket_amount=1000,
		)
		self.assertEqual(filled.remainder, Decimal("875.00"))


class SssTests(unittest.TestCase):
	def test_lookup_returns_the_row_and_refuses_an_empty_schedule(self) -> None:
		shares = lookup_sss_shares(Decimal("1500"), SSS_ROWS)
		self.assertEqual(shares.employee_share, Decimal("70"))
		self.assertEqual(shares.employer_share, Decimal("140"))
		self.assertEqual(shares.ec, Decimal("10"))
		self.assertEqual(shares.components["SSS_MPF_EE"], Decimal("5"))
		self.assertNotEqual(shares.employee_share, Decimal("1500") * Decimal("0.05"))
		with self.assertRaises(ValueError) as raised:
			lookup_sss_shares(Decimal("1500"), [])
		self.assertIn("Official table missing", str(raised.exception))

	def test_first_cutoff_books_nothing_and_final_pay_books_the_month(self) -> None:
		first = sss_shares_for_cutoff(
			Decimal("1500"),
			SSS_ROWS,
			period_start=date(2026, 3, 1),
			period_end=date(2026, 3, 15),
		)
		second = sss_shares_for_cutoff(
			Decimal("1500"),
			SSS_ROWS,
			period_start=date(2026, 3, 16),
			period_end=date(2026, 3, 31),
		)
		final = sss_shares_for_cutoff(
			Decimal("1500"),
			SSS_ROWS,
			period_start=date(2026, 3, 1),
			period_end=date(2026, 3, 12),
			final_pay=True,
		)
		self.assertEqual(first.components, {})
		self.assertEqual(second.components["SSS_EE"], Decimal("70"))
		self.assertEqual(final.components["SSS_EE"], Decimal("70"))

	def test_compensation_base_is_basic_unless_the_flag_is_on(self) -> None:
		lines = [
			EarningLine("BASIC", "10000"),
			EarningLine("OT_ORD", "500"),
			EarningLine("TH13", "800"),
			EarningLine("COLA", "100"),
		]
		self.assertEqual(compensation_for_msc(lines), Decimal("10000"))
		self.assertEqual(compensation_for_msc(lines, include_overtime=True), Decimal("10500"))
		self.assertEqual(
			compensation_for_msc(lines, extra_components=frozenset({"COLA"})),
			Decimal("10100"),
		)


class TaxTests(unittest.TestCase):
	def test_adjusted_base_subtracts_employee_shares_only(self) -> None:
		result = adjust_tax_base(
			[
				EarningLine("BASIC", "10000", tax_applicable=True),
				EarningLine("TH13", "5000", tax_applicable=False),
				EarningLine("SSS_EE", "400"),
				EarningLine("PHIC_EE", "200"),
				EarningLine("HDMF_EE", "100"),
				EarningLine("SSS_MPF_EE", "50"),
				EarningLine("SSS_ER", "800"),
			]
		)
		self.assertEqual(result.taxable_earnings, Decimal("10000.00"))
		self.assertEqual(result.statutory_employee, Decimal("750.00"))
		self.assertEqual(result.adjusted_base, Decimal("9250.00"))
		self.assertEqual(result.non_taxable_earnings, Decimal("5800.00"))

	def test_annualization_uses_the_supplied_brackets(self) -> None:
		result = december_annualization(
			taxable_earnings=6000,
			employee_statutory=0,
			brackets=BRACKETS,
			tax_withheld_on_submitted_slips=100,
		)
		self.assertEqual(result.annual_tax, Decimal("600.00"))
		self.assertEqual(result.remaining_tax, Decimal("500.00"))
		with_previous = december_annualization(
			taxable_earnings=6000,
			employee_statutory=0,
			brackets=BRACKETS,
			previous_employer_compensation=1000,
			previous_employer_tax_withheld=50,
			tax_withheld_on_submitted_slips=100,
		)
		self.assertEqual(with_previous.annual_taxable_compensation, Decimal("7000.00"))
		self.assertEqual(with_previous.annual_tax, Decimal("800.00"))
		self.assertEqual(with_previous.remaining_tax, Decimal("650.00"))
		self.assertEqual(with_previous.withholding_delta(400), Decimal("250.00"))
		self.assertIn("TAX_BASE_NO_DOUBLE_SUBTRACT", result.readings)
		with self.assertRaises(ValueError) as raised:
			december_annualization(taxable_earnings=6000, employee_statutory=0, brackets=[])
		self.assertIn("Official table missing", str(raised.exception))

	def test_gross_mode_subtracts_the_basket_once(self) -> None:
		result = december_annualization(
			taxable_earnings=8000,
			employee_statutory=500,
			de_minimis_within_ceiling=200,
			basket_non_taxable=300,
			earnings_are_taxable_components=False,
			brackets=BRACKETS,
		)
		self.assertEqual(result.annual_taxable_compensation, Decimal("7000.00"))


class NetPayTests(unittest.TestCase):
	def test_company_loan_yields_before_the_agency_loan(self) -> None:
		result = cap_negative_net_pay(
			1000,
			{"WHT": 100, "SSS_EE": 300, "CO_LOAN": 500, "SSS_LOAN": 400},
		)
		self.assertTrue(result.can_submit)
		self.assertEqual(result.net_pay, Decimal("0.00"))
		self.assertEqual(result.deductions["CO_LOAN"], Decimal("200.00"))
		self.assertEqual(result.deductions["SSS_LOAN"], Decimal("400.00"))
		self.assertEqual(result.deductions["SSS_EE"], Decimal("300.00"))
		self.assertTrue(result.needs_written_reason)
		self.assertEqual(result.shortfall["CO_LOAN"], Decimal("300.00"))

	def test_statutory_shortfall_blocks_submit(self) -> None:
		result = cap_negative_net_pay(100, {"SSS_EE": 200, "CO_LOAN": 50})
		self.assertFalse(result.can_submit)
		self.assertEqual(result.deductions["SSS_EE"], Decimal("200.00"))
		self.assertEqual(result.deductions["CO_LOAN"], Decimal("50.00"))

	def test_slip_control_cuts_the_row_and_stores_the_base(self) -> None:
		doc = _Slip()
		message = apply_slip_controls(doc)
		self.assertIsNone(message)
		self.assertEqual(doc.net_pay, Decimal("0.00"))
		self.assertEqual(doc.deductions[2].amount, Decimal("600.00"))
		self.assertEqual(doc.ph_adjusted_tax_base, Decimal("700.00"))
		self.assertIn("CO_LOAN", doc.ph_deduction_shortfall)
		blocked = _Slip()
		blocked.gross_pay = Decimal("100")
		blocked.deductions = [_Row("SSS_EE", Decimal("200"))]
		self.assertIsNotNone(apply_slip_controls(blocked))


class FilingTests(unittest.TestCase):
	def test_1601c_tie_out_and_agency_columns(self) -> None:
		row = FilingRow(
			employee_name="Ana Cruz",
			tin="123",
			gross_compensation=1000,
			de_minimis=100,
			nontaxable_benefits=50,
			statutory_employee=150,
			mwe_exempt=0,
			taxable_compensation=700,
			wht=40,
			sss_number="34",
			philhealth_number="56",
			pagibig_mid="78",
			monthly_basic=800,
			msc_compensation=800,
			monthly_salary_credit=800,
			sss_ee=50,
			sss_er=100,
			sss_ec=10,
			phic_ee=20,
			phic_er=20,
			fund_salary=800,
			hdmf_ee=15,
			hdmf_er=15,
			month="2026-03",
		)
		support = bir_1601c_support([row], employer_tin="999", employer_name="Co", month="2026-03")
		self.assertTrue(support.tie_out_ok)
		self.assertEqual(support.rows[0]["taxable_compensation"], "700.00")
		self.assertIn("eBIRForms", support.text)
		bad = FilingRow(
			employee_name="Ana Cruz",
			gross_compensation=1000,
			de_minimis=0,
			nontaxable_benefits=0,
			statutory_employee=0,
			mwe_exempt=0,
			taxable_compensation=1,
			wht=0,
		)
		broken = bir_1601c_support([bad], employer_tin="999", employer_name="Co", month="2026-03")
		self.assertFalse(broken.tie_out_ok)
		sss = sss_collection_list([row], month="2026-03")
		phic = philhealth_rf1([row], month="2026-03")
		hdmf = pagibig_mcrf([row], month="2026-03")
		self.assertEqual(
			list(sss.rows[0]),
			[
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
			],
		)
		self.assertEqual(list(phic.rows[0]), ["philhealth_number", "employee_name", "monthly_basic", "phic_ee", "phic_er", "month"])
		self.assertEqual(list(hdmf.rows[0]), ["pagibig_mid", "employee_name", "fund_salary", "hdmf_ee", "hdmf_er", "month"])

	def test_alphalist_schedules_and_generic_bank_file(self) -> None:
		mwe = FilingRow(employee_name="MWE", is_mwe=True, separated_on=date(2026, 6, 1), taxable_compensation=0)
		left = FilingRow(employee_name="Left", separated_on=date(2026, 6, 1), taxable_compensation=10)
		prior = FilingRow(employee_name="Prior", previous_employer_tin="111", taxable_compensation=10)
		current = FilingRow(employee_name="Current", taxable_compensation=10, substituted_filing=True)
		lists = bir_alphalist([mwe, left, prior, current], year=2026)
		self.assertEqual(lists["exempt_minimum_wage"].rows[0]["employee_name"], "MWE")
		self.assertEqual(lists["terminated_before_31_december"].rows[0]["employee_name"], "Left")
		self.assertEqual(lists["with_previous_employer"].rows[0]["employee_name"], "Prior")
		self.assertEqual(lists["as_of_31_december_no_previous_employer"].rows[0]["employee_name"], "Current")
		self.assertIn(".DAT", lists["as_of_31_december_no_previous_employer"].text)
		advice = bank_advice(
			[
				FilingRow(employee_name="Ana Cruz", bank_name="Bank", account_number="001", net_pay=500, reference="R1"),
				FilingRow(employee_name="No Account", net_pay=500),
			],
			batch_reference="BATCH",
		)
		self.assertEqual(list(advice.rows[0]), ["bank_name", "account_number", "account_name", "amount", "reference"])
		self.assertEqual(advice.rows[0]["amount"], "500.00")
		self.assertEqual(advice.rows[0]["account_name"], "Ana Cruz")
		self.assertFalse(advice.tie_out_ok)
		self.assertIn("not a proprietary bank layout", advice.text)


class GuardTests(unittest.TestCase):
	def test_every_dual_reading_has_both_sides(self) -> None:
		ids = set()
		for item in READINGS:
			ids.add(item.id)
			self.assertTrue(item.implemented)
			self.assertTrue(item.other)
			self.assertNotEqual(item.implemented, item.other)
		self.assertIn("OT_HOURS_IN_BASIC", ids)
		self.assertIn("SSS_COMPENSATION_BASIC_ONLY", ids)
		self.assertIn("LOAN_YIELD_ORDER", ids)

	def test_app_source_has_no_official_peso_grid(self) -> None:
		root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "nexthrph"))
		banned = ("90000", "90,000", "250000", "400000", "8000000", "2000000")
		allowed = {"official_tables.py"}
		for dirpath, _dirs, files in os.walk(root):
			if os.path.basename(dirpath) == "fixtures":
				continue
			for name in files:
				if name in allowed or not name.endswith((".py", ".json", ".md")):
					continue
				path = os.path.join(dirpath, name)
				with open(path, encoding="utf-8") as handle:
					text = handle.read()
				for token in banned:
					self.assertNotIn(token, text, f"{token} in {path}")

	def test_facade_is_the_calculator(self) -> None:
		self.assertIs(gaps.lookup_sss_shares, lookup_sss_shares)
		self.assertIs(gaps.price_dole_premium_matrix, price_dole_premium_matrix)


class _Row:
	def __init__(self, abbr: str, amount: Decimal, tax_applicable: int = 0) -> None:
		self.abbr = abbr
		self.amount = amount
		self.is_tax_applicable = tax_applicable


class _Slip:
	def __init__(self) -> None:
		self.gross_pay = Decimal("1000")
		self.earnings = [_Row("BASIC", Decimal("1000"), tax_applicable=1)]
		self.deductions = [
			_Row("WHT", Decimal("100")),
			_Row("SSS_EE", Decimal("300")),
			_Row("CO_LOAN", Decimal("800")),
		]
		self.rounded_total = None
		self.base_net_pay = None
		self.base_total_deduction = None


if __name__ == "__main__":
	unittest.main()
