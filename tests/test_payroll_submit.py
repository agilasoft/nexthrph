"""Payroll submit writes the calculators onto the slip. No site is required.

Peso amounts that are not loaded from the fixtures are synthetic. They are not
an SSS, PhilHealth, Pag-IBIG, BIR, or wage-order table. Wage-order fields, the
daily withholding grid, Form 2316 coordinates, and the version 7.3 widths stay
blank.
"""

from __future__ import annotations

import json
import os
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

from nexthrph.contributions import pagibig_premium, philhealth_premium
from nexthrph.official_tables import COMPANY_DEFAULTS
from nexthrph.payroll_submit import (
	DEDUCTION_COMPONENTS,
	EARNING_COMPONENTS,
	EMPLOYER_COMPONENTS,
	EXIT_COMPONENTS,
	AttendanceDay,
	DetailRow,
	PayrollPolicy,
	PriorSlip,
	SlipDraft,
	apply_slip,
	closes_calendar_year,
	component_name,
	component_side,
	component_tax_applicable,
	compose_day_kind,
	intervals_from_punches,
	meal_interval,
)
from nexthrph.holiday_gate import require_complete_holiday_list
from nexthrph.premium import DayFact, price_dole_premium_matrix
from nexthrph.separation import retirement_pay, separation_pay
from nexthrph.sss_lookup import SSSRow, sss_shares_for_cutoff
from nexthrph.tax import Bracket, december_annualization
from nexthrph.thirteenth import EarningLine, SlipSlice, thirteenth_month_pay

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIXTURES = os.path.join(ROOT, "nexthrph", "fixtures")
LAYOUTS = os.path.join(ROOT, "nexthrph", "layouts")


def _load(name):
	with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
		return json.load(handle)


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


def _policy(**kwargs) -> PayrollPolicy:
	values = dict(
		sss_rows=_sss_rows(),
		brackets=[Bracket(0, None, 0)],
		phic_premium_rate=COMPANY_DEFAULTS["phic_premium_rate"],
		phic_income_floor=COMPANY_DEFAULTS["phic_income_floor"],
		phic_income_ceiling=COMPANY_DEFAULTS["phic_income_ceiling"],
		hdmf_ee_rate_low=COMPANY_DEFAULTS["hdmf_ee_rate_low"],
		hdmf_ee_rate_high=COMPANY_DEFAULTS["hdmf_ee_rate_high"],
		hdmf_er_rate=COMPANY_DEFAULTS["hdmf_er_rate"],
		hdmf_fund_salary_threshold=COMPANY_DEFAULTS["hdmf_fund_salary_threshold"],
		hdmf_max_fund_salary=COMPANY_DEFAULTS["hdmf_max_fund_salary"],
		basket_amount=COMPANY_DEFAULTS["exclusion_basket_amount"],
	)
	values.update(kwargs)
	return PayrollPolicy(**values)


def _row(abbr: str, amount: object, tax: bool = False, component: str | None = None) -> DetailRow:
	return DetailRow(abbr, amount, tax, component or abbr)


def _slip(**kwargs) -> SlipDraft:
	values = dict(
		employee="E1",
		start=date(2026, 3, 16),
		end=date(2026, 3, 31),
		pay_basis="Monthly-paid",
		labor_standards_class="Covered",
		rank_for_13th="Rank-and-file",
		monthly_basic=Decimal("20000"),
		earnings=[_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay")],
		deductions=[_row("WHT", Decimal("40"), component="Withholding Tax on Compensation")],
	)
	values.update(kwargs)
	return SlipDraft(**values)


def _rows(slip: SlipDraft, abbr: str, table: str = "earnings") -> list:
	return [row for row in getattr(slip, table) if row.abbr == abbr]


def _one(slip: SlipDraft, abbr: str, table: str = "earnings") -> DetailRow:
	found = _rows(slip, abbr, table)
	if len(found) != 1:
		raise AssertionError(f"{abbr} on {table}: {len(found)}")
	return found[0]


def _cover(start: date, end: date, special: AttendanceDay | None = None) -> list[AttendanceDay]:
	days = []
	cursor = start
	while cursor <= end:
		if special is not None and cursor == special.work_date:
			days.append(special)
		else:
			days.append(
				AttendanceDay(
					cursor,
					kind="ordinary",
					worked=True,
					hours_worked=8,
					hours_known=True,
				)
			)
		cursor += timedelta(days=1)
	return days


class PremiumTests(unittest.TestCase):
	def test_known_overtime_matches_the_matrix_and_a_partial_period_keeps_other_premiums(self) -> None:
		day = AttendanceDay(
			date(2026, 3, 16),
			kind="ordinary",
			worked=True,
			hours_worked=10,
			hours_known=True,
		)
		slip = _slip(
			earnings=[
				_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay"),
				_row("PREM_RH", Decimal("75"), tax=True, component="Regular Holiday Premium"),
			],
			attendance=[day],
		)
		priced = price_dole_premium_matrix(
			pay_basis="Monthly-paid",
			day_kind="ordinary",
			monthly_basic=Decimal("20000"),
			hours_worked=10,
			labor_standards_class="Covered",
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_one(slip, "OT_ORD").amount, priced.amount("OT_ORD"))
		self.assertEqual(_one(slip, "OT_ORD").is_tax_applicable, 1)
		self.assertEqual(_one(slip, "PREM_RH").amount, Decimal("75"))

	def test_a_complete_period_replaces_premiums_the_matrix_did_not_return(self) -> None:
		start, end = date(2026, 3, 16), date(2026, 3, 31)
		special = AttendanceDay(
			date(2026, 3, 20),
			kind="ordinary",
			worked=True,
			hours_worked=10,
			hours_known=True,
		)
		slip = _slip(
			start=start,
			end=end,
			earnings=[
				_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay"),
				_row("PREM_RH", Decimal("75"), tax=True, component="Regular Holiday Premium"),
			],
			attendance=_cover(start, end, special),
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_rows(slip, "PREM_RH"), [])
		self.assertEqual(len(_rows(slip, "OT_ORD")), 1)

	def test_no_attendance_leaves_a_typed_premium(self) -> None:
		slip = _slip(earnings=[
			_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay"),
			_row("OT_ORD", Decimal("80"), tax=True, component="Ordinary Overtime"),
		])
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_one(slip, "OT_ORD").amount, Decimal("80"))

	def test_exempt_class_clears_premiums(self) -> None:
		slip = _slip(
			labor_standards_class="Managerial",
			earnings=[
				_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay"),
				_row("OT_ORD", Decimal("80"), tax=True, component="Ordinary Overtime"),
			],
			attendance=[
				AttendanceDay(date(2026, 3, 16), kind="ordinary", worked=True, hours_worked=10, hours_known=True)
			],
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_rows(slip, "OT_ORD"), [])

	def test_monthly_unworked_holiday_adds_no_component_and_daily_paid_matches_the_matrix(self) -> None:
		holiday = AttendanceDay(
			date(2026, 3, 17),
			kind="regular_holiday",
			worked=False,
			hours_worked=0,
			hours_known=True,
		)
		prior = AttendanceDay(
			date(2026, 3, 16),
			kind="ordinary",
			worked=True,
			hours_worked=8,
			hours_known=True,
		)
		monthly = _slip(attendance=[prior, holiday])
		apply_slip(monthly, _policy(), includes_thirteenth=False)
		self.assertEqual(_rows(monthly, "HOL_UNW"), [])
		daily = _slip(
			start=date(2026, 3, 1),
			end=date(2026, 3, 15),
			pay_basis="Daily-paid",
			monthly_basic=None,
			daily_rate=Decimal("100"),
			earnings=[_row("BASIC", Decimal("1000"), tax=True, component="Basic Pay")],
			attendance=[
				AttendanceDay(date(2026, 3, 1), kind="ordinary", worked=True, hours_worked=8, hours_known=True),
				AttendanceDay(
					date(2026, 3, 2),
					kind="regular_holiday",
					worked=False,
					hours_worked=0,
					hours_known=True,
				),
			],
		)
		priced = price_dole_premium_matrix(
			pay_basis="Daily-paid",
			day_kind="regular_holiday",
			daily_rate=Decimal("100"),
			hours_worked=0,
			labor_standards_class="Covered",
			attendance=[
				DayFact("ordinary", worked=True),
				DayFact("regular_holiday", worked=False),
			],
		)
		apply_slip(daily, _policy(), includes_thirteenth=False)
		self.assertEqual(_one(daily, "HOL_UNW").amount, priced.amount("HOL_UNW"))

	def test_mwe_premium_uses_the_non_taxable_twin(self) -> None:
		day = AttendanceDay(
			date(2026, 3, 16),
			kind="rest_day",
			worked=True,
			hours_worked=8,
			hours_known=True,
		)
		slip = _slip(
			is_mwe=True,
			earnings=[_row("BASIC_MWE", Decimal("20000"), component="Basic Pay (MWE)")],
			attendance=[day],
		)
		priced = price_dole_premium_matrix(
			pay_basis="Monthly-paid",
			day_kind="rest_day",
			monthly_basic=Decimal("20000"),
			hours_worked=8,
			labor_standards_class="Covered",
			is_mwe=True,
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_one(slip, "PREM_RD_MWE").amount, priced.amount("PREM_RD_MWE"))
		self.assertEqual(_one(slip, "PREM_RD_MWE").is_tax_applicable, 0)
		self.assertEqual(_rows(slip, "PREM_RD"), [])

	def test_compressed_workweek_without_a_day_length_refuses_to_assume_eight(self) -> None:
		slip = _slip(
			attendance=[
				AttendanceDay(date(2026, 3, 16), kind="ordinary", worked=True, hours_worked=9, hours_known=True)
			]
		)
		with self.assertRaises(ValueError) as raised:
			apply_slip(
				slip,
				_policy(compressed_workweek=True, ordinary_hours=None),
				includes_thirteenth=False,
			)
		self.assertIn("eight-hour", str(raised.exception))

	def test_regional_mark_does_not_price_and_a_mixed_double_is_refused(self) -> None:
		self.assertEqual(compose_day_kind(holiday_class="Regional"), "ordinary")
		self.assertEqual(
			compose_day_kind(holiday_classes=("Regular", "Regular"), weekly_off=True),
			"double_regular_holiday_rest_day",
		)
		with self.assertRaises(ValueError):
			compose_day_kind(holiday_classes=("Regular", "Special Non-Working"))
		open_in = intervals_from_punches(
			[(datetime(2026, 3, 16, 8, 0), "IN"), (datetime(2026, 3, 16, 12, 0), "IN")]
		)
		self.assertEqual(open_in, ())
		paired = intervals_from_punches(
			[(datetime(2026, 3, 16, 8, 0), "IN"), (datetime(2026, 3, 16, 17, 0), "OUT")]
		)
		self.assertEqual(paired, ((datetime(2026, 3, 16, 8, 0), datetime(2026, 3, 16, 17, 0)),))
		self.assertIsNotNone(meal_interval(date(2026, 3, 16), "12:00-13:00"))
		self.assertIsNone(meal_interval(date(2026, 3, 16), "not a meal"))


class StatutoryTests(unittest.TestCase):
	def test_second_cutoff_books_the_full_month_and_the_first_books_nothing(self) -> None:
		policy = _policy()
		second = _slip()
		apply_slip(second, policy, includes_thirteenth=False)
		sss = sss_shares_for_cutoff(
			Decimal("20000"),
			policy.sss_rows,
			period_start=second.start,
			period_end=second.end,
		)
		phic = philhealth_premium(
			monthly_basic=Decimal("20000"),
			premium_rate=policy.phic_premium_rate,
			income_floor=policy.phic_income_floor,
			income_ceiling=policy.phic_income_ceiling,
		).on_cutoff(period_start=second.start, period_end=second.end)
		hdmf = pagibig_premium(
			fund_salary=Decimal("20000"),
			employee_rate_low=policy.hdmf_ee_rate_low,
			employee_rate_high=policy.hdmf_ee_rate_high,
			employer_rate=policy.hdmf_er_rate,
			fund_salary_threshold=policy.hdmf_fund_salary_threshold,
			maximum_fund_salary=policy.hdmf_max_fund_salary,
		).on_cutoff(period_start=second.start, period_end=second.end)
		self.assertEqual(_one(second, "SSS_EE", "deductions").amount, sss.components["SSS_EE"])
		self.assertEqual(_one(second, "SSS_ER", "employer_contributions").amount, sss.components["SSS_ER"])
		self.assertEqual(_one(second, "PHIC_EE", "deductions").amount, phic.employee_share)
		self.assertEqual(_one(second, "PHIC_ER", "employer_contributions").amount, phic.employer_share)
		self.assertEqual(_one(second, "HDMF_EE", "deductions").amount, hdmf.employee_share)
		self.assertEqual(_one(second, "HDMF_ER", "employer_contributions").amount, hdmf.employer_share)
		self.assertFalse(second.withholding_replaced)
		self.assertNotIn("SSS_ER", {row.abbr for row in second.deductions})
		employee_deductions = sum((row.amount for row in second.deductions), Decimal("0"))
		self.assertEqual(second.net_pay, second.gross_pay - employee_deductions)
		self.assertGreater(
			sum((row.amount for row in second.employer_contributions), Decimal("0")),
			0,
		)

		first = _slip(
			start=date(2026, 3, 1),
			end=date(2026, 3, 15),
			deductions=[
				_row("WHT", Decimal("40"), component="Withholding Tax on Compensation"),
				_row("SSS_EE", Decimal("999"), component="SSS Employee Share"),
				_row("CO_LOAN", Decimal("10"), component="Company Loan"),
			],
		)
		apply_slip(first, policy, includes_thirteenth=False)
		self.assertEqual(_rows(first, "SSS_EE", "deductions"), [])
		self.assertEqual(_rows(first, "PHIC_EE", "deductions"), [])
		self.assertEqual(_rows(first, "HDMF_EE", "deductions"), [])
		self.assertEqual(_one(first, "CO_LOAN", "deductions").amount, Decimal("10"))
		self.assertIn("first bimonthly cutoff", first.ph_calculator_note)

	def test_both_halves_are_the_sss_base_and_philhealth_keeps_monthly_basic(self) -> None:
		policy = _policy()
		slip = _slip(
			monthly_basic=Decimal("20000"),
			earnings=[_row("BASIC", Decimal("10000"), tax=True, component="Basic Pay")],
			prior_slips=[
				PriorSlip(
					date(2026, 3, 1),
					date(2026, 3, 15),
					(EarningLine("BASIC", Decimal("8000"), tax_applicable=True),),
				)
			],
		)
		apply_slip(slip, policy, includes_thirteenth=False)
		earned = sss_shares_for_cutoff(
			Decimal("18000"),
			policy.sss_rows,
			period_start=slip.start,
			period_end=slip.end,
		)
		assignment = sss_shares_for_cutoff(
			Decimal("20000"),
			policy.sss_rows,
			period_start=slip.start,
			period_end=slip.end,
		)
		phic = philhealth_premium(
			monthly_basic=Decimal("20000"),
			premium_rate=policy.phic_premium_rate,
			income_floor=policy.phic_income_floor,
			income_ceiling=policy.phic_income_ceiling,
		).on_cutoff(period_start=slip.start, period_end=slip.end)
		self.assertEqual(_one(slip, "SSS_EE", "deductions").amount, earned.components["SSS_EE"])
		self.assertNotEqual(_one(slip, "SSS_EE", "deductions").amount, assignment.components["SSS_EE"])
		self.assertEqual(_one(slip, "PHIC_EE", "deductions").amount, phic.employee_share)

	def test_overtime_enters_sss_only_when_the_company_flag_is_on(self) -> None:
		earnings = [
			_row("BASIC", Decimal("10000"), tax=True, component="Basic Pay"),
			_row("OT_ORD", Decimal("500"), tax=True, component="Ordinary Overtime"),
		]
		plain = _slip(monthly_basic=Decimal("20000"), earnings=list(earnings))
		flagged = _slip(monthly_basic=Decimal("20000"), earnings=list(earnings))
		apply_slip(plain, _policy(), includes_thirteenth=False)
		apply_slip(flagged, _policy(sss_compensation_includes_ot=True), includes_thirteenth=False)
		without = sss_shares_for_cutoff(
			Decimal("20000"),
			_policy().sss_rows,
			period_start=plain.start,
			period_end=plain.end,
		)
		with_ot = sss_shares_for_cutoff(
			Decimal("20500"),
			_policy().sss_rows,
			period_start=flagged.start,
			period_end=flagged.end,
			include_overtime=True,
		)
		self.assertEqual(_one(plain, "SSS_EE", "deductions").amount, without.components["SSS_EE"])
		self.assertEqual(_one(flagged, "SSS_EE", "deductions").amount, with_ot.components["SSS_EE"])

	def test_a_blank_philhealth_rate_is_not_zero(self) -> None:
		with self.assertRaises(ValueError) as raised:
			apply_slip(_slip(), _policy(phic_premium_rate=None), includes_thirteenth=False)
		self.assertIn("Official table missing", str(raised.exception))

	def test_running_submit_twice_does_not_double_the_shares(self) -> None:
		slip = _slip()
		policy = _policy()
		apply_slip(slip, policy, includes_thirteenth=False)
		first = _one(slip, "SSS_EE", "deductions").amount
		apply_slip(slip, policy, includes_thirteenth=False)
		self.assertEqual(_one(slip, "SSS_EE", "deductions").amount, first)
		self.assertEqual(len(_rows(slip, "SSS_EE", "deductions")), 1)


class ThirteenthAndAnnualizationTests(unittest.TestCase):
	def test_thirteenth_is_written_only_when_the_run_includes_it(self) -> None:
		prior = [
			PriorSlip(
				date(2026, 1, 1),
				date(2026, 1, 31),
				(EarningLine("BASIC", Decimal("20000"), tax_applicable=True),),
			),
			PriorSlip(
				date(2026, 2, 1),
				date(2026, 2, 28),
				(
					EarningLine("BASIC", Decimal("20000"), tax_applicable=True),
					EarningLine("COLA", Decimal("300"), tax_applicable=True),
				),
			),
		]
		included = _slip(prior_slips=prior)
		skipped = _slip(prior_slips=prior)
		policy = _policy()
		apply_slip(included, policy, includes_thirteenth=True)
		apply_slip(skipped, policy, includes_thirteenth=False)
		expected = thirteenth_month_pay(
			[
				SlipSlice(date(2026, 1, 1), date(2026, 1, 31), True, prior[0].earnings),
				SlipSlice(date(2026, 2, 1), date(2026, 2, 28), True, prior[1].earnings),
				SlipSlice(
					included.start,
					included.end,
					True,
					(EarningLine("BASIC", Decimal("20000"), tax_applicable=True),),
				),
			],
			rank_for_13th="Rank-and-file",
			year=2026,
			basket_amount=policy.basket_amount,
		)
		self.assertEqual(_one(included, "TH13").amount, expected.th13)
		self.assertEqual(_one(included, "TH13").is_tax_applicable, 0)
		self.assertEqual(_rows(included, "TH13_TX"), [])
		self.assertEqual(_rows(skipped, "TH13"), [])
		self.assertNotIn("COLA", included.ph_calculator_note)

	def test_a_blank_basket_does_not_split_and_a_typed_line_stays(self) -> None:
		slip = _slip(
			earnings=[
				_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay"),
				_row("TH13", Decimal("50"), component="13th Month within Basket"),
			]
		)
		apply_slip(slip, _policy(basket_amount=None), includes_thirteenth=True)
		self.assertEqual(_one(slip, "TH13").amount, Decimal("50"))
		self.assertEqual(_rows(slip, "TH13_TX"), [])
		self.assertIn("not transcribed", slip.ph_calculator_note)

	def test_managerial_without_a_grant_does_not_keep_a_typed_13th_month(self) -> None:
		slip = _slip(
			rank_for_13th="Managerial",
			earnings=[
				_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay"),
				_row("TH13", Decimal("50"), component="13th Month within Basket"),
			],
		)
		apply_slip(slip, _policy(), includes_thirteenth=True)
		self.assertEqual(_rows(slip, "TH13"), [])

	def test_december_close_replaces_withholding_and_mid_december_does_not(self) -> None:
		policy = _policy(brackets=[Bracket(0, None, 10)])
		closing = _slip(
			start=date(2026, 12, 16),
			end=date(2026, 12, 31),
			previous_employer_compensation=None,
			prior_slips=[
				PriorSlip(
					date(2026, 11, 1),
					date(2026, 11, 30),
					(EarningLine("BASIC", Decimal("20000"), tax_applicable=True),),
					(EarningLine("WHT", Decimal("100")),),
				)
			],
		)
		early = _slip(start=date(2026, 12, 1), end=date(2026, 12, 15))
		apply_slip(closing, policy, includes_thirteenth=False)
		apply_slip(early, policy, includes_thirteenth=False)
		statutory = sum(
			row.amount
			for row in closing.deductions
			if row.abbr in ("SSS_EE", "SSS_MPF_EE", "PHIC_EE", "HDMF_EE")
		)
		expected = december_annualization(
			taxable_earnings=Decimal("40000"),
			employee_statutory=statutory,
			brackets=policy.brackets,
			previous_employer_compensation=0,
			previous_employer_tax_withheld=0,
			tax_withheld_on_submitted_slips=Decimal("100"),
		)
		self.assertEqual(_one(closing, "WHT", "deductions").amount, expected.remaining_tax)
		self.assertNotEqual(
			_one(closing, "WHT", "deductions").amount,
			expected.remaining_tax + Decimal("40"),
		)
		self.assertEqual(_one(early, "WHT", "deductions").amount, Decimal("40"))
		self.assertTrue(closes_calendar_year(date(2026, 12, 31)))
		self.assertFalse(closes_calendar_year(date(2026, 12, 15)))
		self.assertTrue(closing.withholding_replaced)
		self.assertFalse(early.withholding_replaced)

	def test_final_pay_annualizes_and_books_the_month_on_the_first_cutoff(self) -> None:
		slip = _slip(
			start=date(2026, 3, 1),
			end=date(2026, 3, 12),
			final_pay=True,
			previous_employer_compensation="",
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_rows(slip, "WHT", "deductions"), [])
		self.assertEqual(len(_rows(slip, "SSS_EE", "deductions")), 1)
		self.assertIn("BIR tables are not applied", slip.ph_calculator_note)
		self.assertTrue(slip.withholding_replaced)


class CatalogAndBlankTests(unittest.TestCase):
	def test_component_names_match_the_fixture(self) -> None:
		by_abbr = {row["salary_component_abbr"]: row for row in _load("03_salary_component.json")}
		catalog = {**EARNING_COMPONENTS, **EXIT_COMPONENTS, **DEDUCTION_COMPONENTS, **EMPLOYER_COMPONENTS}
		sides = {
			"Earning": "earning",
			"Deduction": "deduction",
			"Employer Contribution": "employer",
		}
		for abbr, name in catalog.items():
			row = by_abbr[abbr]
			self.assertEqual(component_name(abbr), name)
			self.assertEqual(row["salary_component"], name)
			self.assertEqual(component_side(abbr), sides[row["type"]])
			self.assertEqual(bool(row["is_tax_applicable"]), component_tax_applicable(abbr))
		for abbr in ("OT_ORD", "PREM_RH", "HOL_UNW"):
			twin = by_abbr[f"{abbr}_MWE"]
			self.assertEqual(component_name(f"{abbr}_MWE"), twin["salary_component"])
			self.assertEqual(twin["is_tax_applicable"], 0)
			self.assertFalse(component_tax_applicable(f"{abbr}_MWE"))

	def test_blanks_and_the_submit_hook_stay_in_place(self) -> None:
		for name in ("payroll_submit.py", "payroll_desk.py"):
			with open(os.path.join(ROOT, "nexthrph", name), encoding="utf-8") as handle:
				text = handle.read()
			for token in ("daily_minimum_basic", "bir_form_2316", "7.3"):
				self.assertNotIn(token, text, name)
		daily = next(
			row for row in _load("13_ph_frequency_withholding_table.json") if row["frequency"] == "Daily"
		)
		self.assertEqual(daily["rows"], [])
		with open(os.path.join(LAYOUTS, "bir_form_2316.json"), encoding="utf-8") as handle:
			form = json.load(handle)
		self.assertTrue(all(item["page"] is None and item["x"] is None and item["y"] is None for item in form["items"]))
		fields = {row["fieldname"]: row for row in _load("01_custom_field.json")}
		self.assertEqual(fields["includes_thirteenth"]["default"], "0")
		self.assertNotIn("default", fields["daily_minimum_basic"])
		with open(os.path.join(ROOT, "nexthrph", "hooks.py"), encoding="utf-8") as handle:
			hooks = handle.read()
		self.assertIn("nexthrph.advisory_desk.before_payroll_submit", hooks)
		self.assertIn("nexthrph.payroll_desk.before_payroll_submit", hooks)
		self.assertIn("nexthrph.holiday_desk.before_holiday_list_assignment", hooks)
		with open(os.path.join(ROOT, "nexthrph", "payroll_desk.py"), encoding="utf-8") as handle:
			desk = handle.read()
		self.assertIn("require_payroll_input", desk)
		with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as handle:
			readme = handle.read()
		self.assertNotIn("width 0", readme)
		self.assertIn("September 2021", readme)
		self.assertIn("version 7.3", readme.lower())
		self.assertIn("not in the layout", readme)

	def test_frappe_shaped_slip_appends_rows(self) -> None:
		slip = _FrappeSlip(
			employee="E1",
			start=date(2026, 3, 16),
			end=date(2026, 3, 31),
			pay_basis="Monthly-paid",
			labor_standards_class="Covered",
			monthly_basic=Decimal("20000"),
			earnings=[_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay")],
			deductions=[_row("WHT", Decimal("40"), component="Withholding Tax on Compensation")],
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(len(_rows(slip, "SSS_EE", "deductions")), 1)
		self.assertEqual(len(_rows(slip, "SSS_ER", "employer_contributions")), 1)
		self.assertTrue(slip.appended)


class ExitPayTests(unittest.TestCase):
	def test_redundancy_on_final_pay_matches_separation_pay(self) -> None:
		slip = _slip(
			start=date(2026, 3, 1),
			end=date(2026, 3, 12),
			final_pay=True,
			separation_ground="Redundancy",
			service_start=date(2024, 1, 1),
			service_end=date(2026, 3, 12),
			earnings=[
				_row("BASIC", Decimal("10000"), tax=True, component="Basic Pay"),
				_row("SEP_TX", Decimal("50"), tax=True, component="Separation or Gratuity Taxable"),
			],
		)
		expected = separation_pay(
			ground="Redundancy",
			date_of_joining=date(2024, 1, 1),
			separation_date=date(2026, 3, 12),
			monthly_basic=Decimal("20000"),
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_one(slip, "SEP_PAY").amount, expected.amount)
		self.assertEqual(_one(slip, "SEP_PAY").is_tax_applicable, 0)
		self.assertEqual(_rows(slip, "SEP_TX"), [])
		self.assertEqual(_rows(slip, "RET_PAY"), [])

	def test_a_blank_ground_leaves_a_typed_line(self) -> None:
		slip = _slip(
			final_pay=True,
			earnings=[
				_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay"),
				_row("SEP_PAY", Decimal("80"), component="Separation Pay Excluded"),
			],
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_one(slip, "SEP_PAY").amount, Decimal("80"))
		self.assertIn("Separation ground is blank", slip.ph_calculator_note)

	def test_a_ground_on_an_ordinary_slip_is_not_paid(self) -> None:
		slip = _slip(separation_ground="Redundancy", service_start=date(2020, 1, 1))
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_rows(slip, "SEP_PAY"), [])

	def test_resignation_without_a_policy_amount_keeps_a_typed_line(self) -> None:
		slip = _slip(
			final_pay=True,
			separation_ground="Resignation",
			service_start=date(2020, 1, 1),
			service_end=date(2026, 3, 31),
			earnings=[
				_row("BASIC", Decimal("20000"), tax=True, component="Basic Pay"),
				_row("SEP_TX", Decimal("75"), tax=True, component="Separation or Gratuity Taxable"),
			],
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_one(slip, "SEP_TX").amount, Decimal("75"))
		self.assertIn("No statutory separation pay", slip.ph_calculator_note)

	def test_retirement_matches_the_formula_and_a_missing_birth_date_still_books_it(self) -> None:
		slip = _slip(
			final_pay=True,
			separation_ground="Retirement",
			service_start=date(2010, 6, 1),
			service_end=date(2026, 3, 31),
		)
		expected = retirement_pay(
			date_of_joining=date(2010, 6, 1),
			retirement_date=date(2026, 3, 31),
			pay_basis="Monthly-paid",
			monthly_basic=Decimal("20000"),
			eemr_factor=365,
		)
		apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertEqual(_one(slip, "RET_PAY").amount, expected.amount)
		self.assertEqual(_one(slip, "RET_PAY").is_tax_applicable, 0)
		self.assertIn("Age was not supplied", slip.ph_calculator_note)

	def test_joining_date_is_required_before_an_exit_amount(self) -> None:
		slip = _slip(final_pay=True, separation_ground="Retrenchment")
		with self.assertRaises(ValueError) as raised:
			apply_slip(slip, _policy(), includes_thirteenth=False)
		self.assertIn("Date of joining is blank", str(raised.exception))

	def test_an_incomplete_holiday_list_is_not_assigned(self) -> None:
		with self.assertRaises(ValueError) as raised:
			require_complete_holiday_list(0)
		self.assertIn("No holiday date was added", str(raised.exception))
		require_complete_holiday_list(1)


class _FrappeSlip(SlipDraft):
	doctype = "Salary Slip"
	appended = False

	def get(self, fieldname):
		return getattr(self, fieldname)

	def append(self, fieldname, value):
		self.appended = True
		getattr(self, fieldname).append(
			DetailRow(
				value["abbr"],
				value["amount"],
				bool(value["is_tax_applicable"]),
				value["salary_component"],
			)
		)

	def remove(self, row) -> None:
		for fieldname in ("earnings", "deductions", "employer_contributions"):
			rows = getattr(self, fieldname)
			if row in rows:
				rows.remove(row)
				return


if __name__ == "__main__":
	unittest.main()
