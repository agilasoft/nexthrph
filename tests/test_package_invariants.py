"""Guards for the configuration package. No Frappe site is required."""

from __future__ import annotations

import filecmp
import json
import os
import tempfile
import unittest
from datetime import date

from nexthrph import gaps
from nexthrph.build_fixtures import write_all
from nexthrph.employer_choices import CHOICES, OPEN_ITEMS, frappe_default
from nexthrph.company_scope import (
	income_tax_slab_name,
	payroll_period_name,
	record_status,
	structure_name,
)
from nexthrph.payroll_amounts import (
	amount_after_payment_days,
	basic_pay_formula,
	formula_amount,
	inclusive_days,
	monthly_tax_periods,
	projected_structured_taxable,
	tax_sub_periods,
)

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
    "previous_employer_gross_compensation",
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
        frequency = _load("13_ph_frequency_withholding_table.json")
        self.assertEqual(
            {row["frequency"] for row in frequency},
            {"Daily", "Weekly", "Semi-monthly", "Monthly"},
        )
        for row in frequency:
            self.assertEqual(row["rows"], [])
            self.assertEqual(row["issuance_ref"], "")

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
        self.assertEqual(fields["sil_accrual"]["default"], "Anniversary grant")
        self.assertEqual(fields["prior_employer_amount_basis"]["default"], "2316 taxable line")
        self.assertEqual(fields["tax_agent_accepted"]["default"], "0")

    def test_open_choices_match_the_package_defaults(self) -> None:
        rows = _load("01_custom_field.json")
        fields = {row["fieldname"]: row for row in rows}
        self.assertEqual(set(OPEN_ITEMS), {f"O{index}" for index in range(1, 25)})
        for item_id, names in OPEN_ITEMS.items():
            for name in names:
                self.assertIn(name, fields, item_id)
        for choice in CHOICES:
            row = fields[choice.fieldname]
            encoded = frappe_default(choice)
            if encoded is None:
                self.assertNotIn("default", row, choice.fieldname)
            else:
                self.assertEqual(row.get("default"), encoded, choice.fieldname)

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
                self.assertEqual(line["formula"], basic_pay_formula(row["payroll_frequency"]))
                self.assertNotIn("payment_days", line["formula"])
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
        cancelled_states = [row for row in workflow["states"] if row["doc_status"] == "2"]
        self.assertEqual(len(cancelled_states), 1)
        self.assertEqual(cancelled_states[0]["state"], "PH Cancelled")
        cancel = next(
            row for row in workflow["transitions"] if row["action"] == "PH Cancel Payroll"
        )
        self.assertEqual(cancel["state"], "PH Submitted")
        self.assertEqual(cancel["next_state"], "PH Cancelled")
        self.assertEqual(cancel["allowed"], "HR Manager")
        self.assertEqual(cancel["allow_self_approval"], 1)
        state_names = {row["name"] for row in _load("08_workflow_state.json")}
        action_names = {row["name"] for row in _load("09_workflow_action_master.json")}
        self.assertIn("PH Cancelled", state_names)
        self.assertIn("PH Cancel Payroll", action_names)

    def test_bimonthly_basic_is_half_before_payment_days(self) -> None:
        monthly = 30000
        half = formula_amount(monthly, "Bimonthly")
        self.assertEqual(basic_pay_formula("Bimonthly"), "base / 2")
        self.assertEqual(basic_pay_formula("Monthly"), "base")
        self.assertAlmostEqual(half, 15000, places=2)
        first_cutoff = amount_after_payment_days(half, 15, 15)
        second_cutoff = amount_after_payment_days(half, 16, 16)
        self.assertAlmostEqual(first_cutoff, 15000, places=2)
        self.assertAlmostEqual(second_cutoff, 15000, places=2)
        self.assertAlmostEqual(first_cutoff + second_cutoff, monthly, places=2)
        unpaid_day = amount_after_payment_days(half, 14, 15)
        self.assertAlmostEqual(unpaid_day, 14000, places=2)
        full_month = amount_after_payment_days(formula_amount(monthly, "Monthly"), 30, 30)
        self.assertAlmostEqual(full_month, monthly, places=2)
        self.assertAlmostEqual(
            amount_after_payment_days(monthly, 29, 30),
            29000,
            places=2,
        )
        year_start = date(2026, 1, 1)
        year_end = date(2026, 12, 31)
        self.assertEqual(inclusive_days(year_start, year_end), 365)
        self.assertEqual(monthly_tax_periods(year_end, year_start), 12)
        year_of_base = monthly * 12
        projections = []
        for days in (13, 14, 15, 16):
            self.assertAlmostEqual(tax_sub_periods(365, days), 365 / days)
            projected = projected_structured_taxable(half, 365, days)
            projections.append(projected)
            self.assertAlmostEqual(projected, half * round(365 / days), places=2)
        self.assertAlmostEqual(projections[2], year_of_base, places=2)
        self.assertAlmostEqual(projections[0], half * 28, places=2)
        self.assertAlmostEqual(projections[1], half * 26, places=2)
        self.assertAlmostEqual(projections[3], half * 23, places=2)
        self.assertGreater(abs(projections[0] - year_of_base), 1)
        self.assertGreater(abs(projections[1] - year_of_base), 1)
        self.assertGreater(abs(projections[3] - year_of_base), 1)
        self.assertEqual(inclusive_days(date(2026, 1, 16), date(2026, 1, 31)), 16)
        self.assertEqual(inclusive_days(date(2026, 1, 16), year_end), 350)
        self.assertAlmostEqual(
            projected_structured_taxable(half, 365, 16, remaining_days=350),
            half * round(350 / 16),
            places=2,
        )
        self.assertAlmostEqual(tax_sub_periods(366, 16), 366 / 16)
        self.assertNotEqual(round(366 / 16), 24)

    def test_second_company_gets_its_own_records(self) -> None:
        templates = (
            "PH Monthly-Paid Rank and File",
            "PH Monthly-Paid MWE",
            "PH Managerial",
        )
        alpha = "Alpha Philippines"
        beta = "Beta Philippines"
        for template in templates:
            self.assertNotEqual(structure_name(template, alpha), structure_name(template, beta))
            self.assertNotEqual(structure_name(template, alpha), template)
        self.assertNotEqual(payroll_period_name(2026, alpha), payroll_period_name(2026, beta))
        self.assertNotEqual(
            income_tax_slab_name("2026-01-01", alpha),
            income_tax_slab_name("2026-01-01", beta),
        )
        self.assertEqual(record_status(False, None, beta), "missing")
        self.assertEqual(record_status(True, alpha, alpha), "same")
        self.assertEqual(record_status(True, alpha, beta), "other")
        self.assertEqual(record_status(True, None, beta), "other")
        with self.assertRaises(ValueError):
            structure_name(templates[0], "A" * 120)
        _install_two_companies()

    def test_gap_names_point_at_calculators(self) -> None:
        from nexthrph.premium import price_dole_premium_matrix
        from nexthrph.separation import retirement_pay, separation_pay
        from nexthrph.sss_lookup import lookup_sss_shares
        from nexthrph.tax import adjust_tax_base
        from nexthrph.thirteenth import thirteenth_month_pay

        self.assertIs(gaps.price_dole_premium_matrix, price_dole_premium_matrix)
        self.assertIs(gaps.separation_pay, separation_pay)
        self.assertIs(gaps.retirement_pay, retirement_pay)
        self.assertIs(gaps.lookup_sss_shares, lookup_sss_shares)
        self.assertIs(gaps.thirteenth_month_pay, thirteenth_month_pay)
        self.assertIs(gaps.adjust_tax_base, adjust_tax_base)


class _Bracket:
    def __init__(self) -> None:
        self.from_amount = 0
        self.to_amount = 0
        self.percent_deduction = 0


class _ValidationError(Exception):
    pass


class _Doc:
    def __init__(self, data: dict) -> None:
        object.__setattr__(self, "_data", {})
        for key, value in data.items():
            setattr(self, key, value)

    def __setattr__(self, key: str, value: object) -> None:
        self._data[key] = value
        object.__setattr__(self, key, value)

    def insert(self, ignore_permissions: bool = True) -> "_Doc":
        if not self._data.get("name"):
            self.name = f"{self.doctype}-{len(_DB.rows) + 1}"
        _DB.rows[(self.doctype, self.name)] = self
        return self


class _DB:
    rows: dict = {}

    def exists(self, doctype: str, name: str) -> bool:
        return (doctype, name) in self.rows

    def get_value(self, doctype: str, name, field: str):
        if isinstance(name, dict):
            for (stored_doctype, _stored_name), doc in self.rows.items():
                if stored_doctype != doctype:
                    continue
                if all(getattr(doc, key, None) == value for key, value in name.items()):
                    return getattr(doc, field)
            return None
        doc = self.rows.get((doctype, name))
        if doc is None:
            return None
        return getattr(doc, field, None)

    def sql(self, query: str, params: dict) -> list:
        if "tabPayroll Period" in query:
            doctype, start_field, end_field = "Payroll Period", "start_date", "end_date"
        elif "tabLeave Period" in query:
            doctype, start_field, end_field = "Leave Period", "from_date", "to_date"
        else:
            raise AssertionError(query)
        start, end = params["start"], params["end"]
        for (stored_doctype, _stored_name), doc in self.rows.items():
            if stored_doctype != doctype or doc.company != params["company"]:
                continue
            row_start = getattr(doc, start_field)
            row_end = getattr(doc, end_field)
            overlaps = (
                start <= row_start <= end
                or start <= row_end <= end
                or (row_start < start and row_end > end)
            )
            if overlaps:
                return [doc.name]
        return []

    def get_all(self, doctype: str, pluck: str | None = None) -> list:
        return [name for (stored_doctype, name) in self.rows if stored_doctype == doctype]


_DB = _DB()


def _store(data: dict) -> _Doc:
    doc = _Doc(data)
    _DB.rows[(doc.doctype, doc.name)] = doc
    return doc


def _install_two_companies() -> None:
    """Run install_for_company against an in-memory site with two PHP companies.

    An unscoped Payroll Period named PH Calendar 2026 already belongs to the
    first company. The second company must still receive its own period.
    """
    import sys
    import types
    from datetime import date

    utils = types.ModuleType("frappe.utils")

    def getdate(value):
        if isinstance(value, date):
            return value
        year, month, day = str(value).split("-")
        return date(int(year), int(month), int(day))

    utils.getdate = getdate
    utils.today = lambda: "2026-06-15"
    frappe_mod = types.ModuleType("frappe")
    frappe_mod.utils = utils
    frappe_mod.db = _DB
    frappe_mod.ValidationError = _ValidationError
    frappe_mod.throw = lambda message: (_ for _ in ()).throw(_ValidationError(str(message)))
    frappe_mod.get_doc = lambda arg, name=None: (
        _Doc(arg) if isinstance(arg, dict) else _DB.rows[(arg, name)]
    )
    frappe_mod.get_all = _DB.get_all
    sys.modules["frappe"] = frappe_mod
    sys.modules["frappe.utils"] = utils

    import importlib

    import nexthrph.setup as setup

    setup = importlib.reload(setup)

    _DB.rows.clear()
    alpha = "Alpha Philippines"
    beta = "Beta Philippines"
    _store({"doctype": "Company", "name": alpha, "default_currency": "PHP"})
    _store({"doctype": "Company", "name": beta, "default_currency": "PHP"})
    _store(
        {
            "doctype": "Payroll Period",
            "name": "PH Calendar 2026",
            "company": alpha,
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        }
    )
    _store(
        {
            "doctype": "PH Withholding Table",
            "name": "register",
            "effective_from": "2026-01-01",
            "issuance_ref": "NOT-A-BIR-TABLE",
            "standard_tax_exemption_amount": 0,
            "brackets": [_Bracket()],
        }
    )

    first = setup.install_for_company(alpha)
    second = setup.install_for_company(beta)
    assert "PH Calendar 2026" not in first["created"]["payroll_periods"]
    assert "PH Calendar 2026" not in first["already_present"]["payroll_periods"]
    assert any("overlaps" in line and alpha in line for line in first["skipped"])
    assert second["already_present"]["structures"] == []
    assert second["already_present"]["payroll_periods"] == []
    assert "PH Calendar 2026 - Beta Philippines" in second["created"]["payroll_periods"]
    assert set(first["created"]["structures"]).isdisjoint(second["created"]["structures"])

    again = setup.install_for_company(alpha)
    assert again["created"]["structures"] == []
    assert structure_name("PH Managerial", alpha) in again["already_present"]["structures"]
    assert "PH Calendar 2026" not in again["already_present"]["payroll_periods"]

    for doc in _DB.rows.values():
        if doc.doctype != "Salary Structure":
            continue
        formula = doc.earnings[0]["formula"]
        if "Managerial" in doc.name:
            assert formula == "base", doc.name
        else:
            assert formula == "base / 2", doc.name
        assert doc.company in (alpha, beta)

    slab_alpha = setup.create_income_tax_slab_from_register(alpha)
    slab_beta = setup.create_income_tax_slab_from_register(beta)
    assert slab_alpha["created"] == income_tax_slab_name("2026-01-01", alpha)
    assert slab_beta["created"] == income_tax_slab_name("2026-01-01", beta)
    assert slab_alpha["created"] != slab_beta["created"]
    repeat = setup.create_income_tax_slab_from_register(alpha)
    assert repeat["already_present"] == slab_alpha["created"]
    assert repeat["created"] is None
    copied = _DB.rows[("Income Tax Slab", slab_alpha["created"])]
    assert copied.company == alpha
    assert copied.standard_tax_exemption_amount == 0
    assert len(copied.slabs) == 1
    assert copied.slabs[0]["percent_deduction"] == 0
    assert "to_amount" not in copied.slabs[0]

    owned = _DB.rows[("Salary Structure", structure_name("PH Managerial", alpha))]
    owned.company = beta
    try:
        setup.install_for_company(alpha)
    except _ValidationError as exc:
        assert "not Alpha Philippines" in str(exc)
    else:
        raise AssertionError("a record owned by the other company was treated as done")


if __name__ == "__main__":
    unittest.main()
