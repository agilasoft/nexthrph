"""Guards for the configuration package. No Frappe site is required."""

from __future__ import annotations

import filecmp
import json
import os
import tempfile
import unittest

from nexthrph import gaps
from nexthrph.build_fixtures import write_all

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIXTURES = os.path.join(ROOT, "nexthrph", "fixtures")
DATA = os.path.join(ROOT, "nexthrph", "data")

FIXED_HOLIDAYS = {
    2026: {
        "2026-01-01",
        "2026-04-09",
        "2026-05-01",
        "2026-06-12",
        "2026-08-31",
        "2026-11-30",
        "2026-12-25",
        "2026-12-30",
    },
    2027: {
        "2027-01-01",
        "2027-04-09",
        "2027-05-01",
        "2027-06-12",
        "2027-08-30",
        "2027-11-30",
        "2027-12-25",
        "2027-12-30",
    },
}

FORBIDDEN_HOLIDAY_WORDS = (
    "Maundy",
    "Good Friday",
    "Eid",
    "Ninoy",
    "All Saints",
    "Immaculate",
    "Christmas Eve",
    "Black Saturday",
    "All Souls",
)

BLANK_COMPANY_FIELDS = (
    "phic_premium_rate",
    "phic_income_floor",
    "phic_income_ceiling",
    "hdmf_ee_rate_low",
    "hdmf_ee_rate_high",
    "hdmf_er_rate",
    "hdmf_fund_salary_threshold",
    "hdmf_max_fund_salary",
    "exclusion_basket_amount",
    "dm_monetized_vl_days",
    "dm_medical_dependents_monthly",
    "dm_rice_monthly",
    "dm_uniform_annual",
    "dm_medical_assistance_annual",
    "dm_laundry_monthly",
    "dm_achievement_award_annual",
    "dm_gifts_annual",
    "dm_ot_meal_percent_of_regional_minimum",
    "dm_cba_productivity_annual",
    "daily_minimum_basic",
    "daily_cola",
)


def _load(name: str):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return json.load(handle)


class PackageInvariants(unittest.TestCase):
    def test_committed_files_match_the_generator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fixtures = os.path.join(tmp, "fixtures")
            data = os.path.join(tmp, "data")
            write_all(fixtures, data)
            committed = sorted(os.listdir(FIXTURES))
            self.assertEqual(committed, sorted(os.listdir(fixtures)))
            for name in committed:
                self.assertTrue(
                    filecmp.cmp(
                        os.path.join(FIXTURES, name),
                        os.path.join(fixtures, name),
                        shallow=False,
                    ),
                    name,
                )
            self.assertTrue(
                filecmp.cmp(
                    os.path.join(DATA, "salary_structures.json"),
                    os.path.join(data, "salary_structures.json"),
                    shallow=False,
                )
            )

    def test_no_invented_rates_or_formulas(self) -> None:
        components = _load("03_salary_component.json")
        for row in components:
            self.assertNotIn("formula", row)
            self.assertEqual(row["amount_based_on_formula"], 0)
            self.assertEqual(row["amount"], 0)
            self.assertEqual(row["exempted_from_income_tax"], 0)
            self.assertEqual(row["round_to_the_nearest_integer"], 0)
        names = {row["salary_component"] for row in components}
        self.assertNotIn("Hazard Pay", names)
        self.assertIn("Basic Pay (MWE)", names)
        basic = next(row for row in components if row["salary_component_abbr"] == "BASIC")
        mwe = next(row for row in components if row["salary_component_abbr"] == "BASIC_MWE")
        self.assertEqual(basic["is_tax_applicable"], 1)
        self.assertEqual(mwe["is_tax_applicable"], 0)
        self.assertEqual(basic["depends_on_payment_days"], 1)
        phic = next(row for row in components if row["salary_component_abbr"] == "PHIC_EE")
        self.assertEqual(phic["depends_on_payment_days"], 0)

    def test_statutory_registers_are_empty(self) -> None:
        schedules = _load("11_ph_sss_contribution_schedule.json")
        self.assertEqual(len(schedules), 1)
        self.assertEqual(schedules[0]["rows"], [])
        self.assertEqual(schedules[0]["circular_ref"], "")
        tables = _load("12_ph_withholding_table.json")
        self.assertEqual(tables[0]["brackets"], [])
        self.assertEqual(tables[0]["standard_tax_exemption_amount"], 0)
        self.assertEqual(tables[0]["issuance_ref"], "")

    def test_policy_amounts_have_no_default(self) -> None:
        rows = _load("01_custom_field.json")
        fields = {row["fieldname"]: row for row in rows}
        for fieldname in BLANK_COMPANY_FIELDS:
            matches = [row for row in rows if row["fieldname"] == fieldname]
            self.assertTrue(matches, fieldname)
            for row in matches:
                self.assertNotIn("default", row, fieldname)
        self.assertEqual(fields["eemr_factor"]["default"], "365")
        self.assertEqual(fields["phic_equal_sharing"]["default"], "1")
        self.assertEqual(fields["sss_compensation_includes_ot"]["default"], "0")
        self.assertEqual(fields["is_mwe"]["default"], "0")
        self.assertEqual(fields["list_complete"]["default"], "0")

    def test_holiday_lists_are_fixed_dates_only(self) -> None:
        lists = _load("06_holiday_list.json")
        self.assertEqual(len(lists), 2)
        for row in lists:
            year = int(row["from_date"][:4])
            self.assertEqual(row["list_complete"], 0)
            self.assertEqual(row["proclamation_ref"], "")
            dates = {holiday["holiday_date"] for holiday in row["holidays"]}
            self.assertEqual(dates, FIXED_HOLIDAYS[year])
            for holiday in row["holidays"]:
                self.assertEqual(holiday["holiday_class"], "Regular")
                self.assertEqual(holiday["weekly_off"], 0)
                for word in FORBIDDEN_HOLIDAY_WORDS:
                    self.assertNotIn(word, holiday["description"])

    def test_structures_are_drafts_without_statutory_formulas(self) -> None:
        with open(os.path.join(DATA, "salary_structures.json"), encoding="utf-8") as handle:
            structures = json.load(handle)
        by_name = {row["name"]: row for row in structures}
        self.assertEqual(set(by_name), {
            "PH Monthly-Paid Rank and File",
            "PH Monthly-Paid MWE",
            "PH Managerial",
        })
        self.assertNotIn("company", by_name["PH Monthly-Paid Rank and File"])
        for name in ("PH Monthly-Paid Rank and File", "PH Monthly-Paid MWE"):
            self.assertEqual(by_name[name]["payroll_frequency"], "Bimonthly")
        self.assertEqual(by_name["PH Managerial"]["payroll_frequency"], "Monthly")
        allowed_earnings = {
            "PH Monthly-Paid Rank and File": {"BASIC"},
            "PH Monthly-Paid MWE": {"BASIC_MWE"},
            "PH Managerial": {"BASIC"},
        }
        for name, row in by_name.items():
            self.assertEqual(row["currency"], "PHP")
            self.assertEqual(row["employer_contributions"], [])
            earning_abbrs = {line["abbr"] for line in row["earnings"]}
            deduction_abbrs = {line["abbr"] for line in row["deductions"]}
            self.assertEqual(earning_abbrs, allowed_earnings[name])
            self.assertEqual(deduction_abbrs, {"WHT"})
            for line in row["earnings"]:
                self.assertEqual(line["formula"], "base")
            for line in row["deductions"]:
                self.assertNotIn("formula", line)

    def test_leave_and_employment_defaults(self) -> None:
        types = {row["employee_type_name"] for row in _load("02_employment_type.json")}
        self.assertEqual(
            types,
            {"Regular", "Probationary", "Project", "Seasonal", "Casual", "Fixed-term"},
        )
        leaves = {row["leave_type_name"]: row for row in _load("04_leave_type.json")}
        self.assertEqual(leaves["SIL"]["max_leaves_allowed"], 5)
        self.assertEqual(leaves["SIL"]["allow_encashment"], 1)
        self.assertEqual(leaves["SIL"]["applicable_after"], 365)
        self.assertEqual(leaves["Vacation Leave"]["is_earned_leave"], 0)
        self.assertNotIn("max_leaves_allowed", leaves["Vacation Leave"])
        self.assertEqual(leaves["Maternity Leave"]["include_holiday"], 1)
        self.assertEqual(leaves["Leave Without Pay"]["is_lwp"], 1)

    def test_shift_does_not_price_overtime(self) -> None:
        shifts = _load("05_shift_type.json")
        self.assertEqual(len(shifts), 1)
        self.assertEqual(shifts[0]["allow_overtime"], 0)
        self.assertEqual(shifts[0]["enable_auto_attendance"], 0)
        self.assertEqual(shifts[0]["unpaid_meal"], "12:00-13:00")

    def test_workflow_is_inactive_and_blocks_self_approval(self) -> None:
        workflow = _load("10_workflow.json")[0]
        self.assertEqual(workflow["is_active"], 0)
        submit = next(
            row for row in workflow["transitions"] if row["action"] == "PH Submit Payroll"
        )
        self.assertEqual(submit["allow_self_approval"], 0)
        self.assertEqual(submit["allowed"], "HR Manager")

    def test_gaps_do_not_return_amounts(self) -> None:
        for fn in (
            gaps.price_dole_premium_matrix,
            gaps.separation_pay,
            gaps.retirement_pay,
            gaps.lookup_sss_shares,
            gaps.thirteenth_month_pay,
            gaps.adjust_tax_base,
        ):
            with self.assertRaises(NotImplementedError):
                fn(base=20000)


if __name__ == "__main__":
    unittest.main()
