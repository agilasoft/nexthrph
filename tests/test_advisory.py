"""Site-free tests for the statutory advisory check. No peso figures."""

from __future__ import annotations

import ast
import json
import os
import unittest
from datetime import date, timedelta

from nexthrph.advisory import (
	APPLIED,
	CHANGE_PENDING,
	DRAFT,
	IN_REVIEW,
	MONTHLY,
	NOT_OPENED,
	OUT_OF_CYCLE,
	RESULT_CHANGE,
	RESULT_NO_CHANGE,
	SOURCES,
	STATUS_NO_CHANGE,
	YEAR_TURN,
	AdvisoryRun,
	LinkedCheck,
	OpenEffectivity,
	OpenedRun,
	SourceRow,
	YearTurnCheck,
	assign_actors,
	auto_repeat_plans,
	baseline_previous,
	change_blocks_payroll,
	is_scheduled_open,
	is_this_repeats_copy,
	shared_copy_status,
	shared_open_decision,
	next_year_turn_open,
	payroll_month_for,
	payroll_submit_block,
	pin_target,
	previous_from_approved,
	seed_sources,
	template_run,
	validate_run,
	with_previous,
	year_turn_plan_dates,
)
from nexthrph.official_tables import (
	BASKET_REF,
	BIR_WHT_REF,
	DE_MINIMIS_REF,
	PAGIBIG_CIRCULAR_REF,
	PHILHEALTH_ADVISORY_REF,
	SSS_CIRCULAR_REF,
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIXTURES = os.path.join(ROOT, "nexthrph", "fixtures")
OFFICER = "payroll@example.com"
REVIEWER = "finance@example.com"


def _load(name: str):
	with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
		return json.load(handle)


def _row(source: str, **kwargs) -> SourceRow:
	spec = next(item for item in SOURCES if item.source == source)
	base = dict(
		source=spec.source,
		url=spec.url,
		tables=spec.tables,
		previous_issuance=spec.baseline_issuance,
		result=NOT_OPENED,
	)
	base.update(kwargs)
	return SourceRow(**base)


def _done(source: str, result: str = RESULT_NO_CHANGE, **kwargs) -> SourceRow:
	values = dict(
		issuance_seen=f"{source} on file",
		attachment=f"{source}.pdf",
		result=result,
	)
	values.update(kwargs)
	return _row(source, **values)


def _no_change_run(**kwargs) -> AdvisoryRun:
	sources = tuple(_done(spec.source) for spec in SOURCES)
	base = dict(
		run_type=MONTHLY,
		status=STATUS_NO_CHANGE,
		payroll_month=date(2027, 1, 1),
		opened_on=date(2026, 12, 20),
		company="Acme",
		prepared_by=OFFICER,
		approved_by=REVIEWER,
		sources=sources,
	)
	base.update(kwargs)
	return AdvisoryRun(**base)


class CatalogTests(unittest.TestCase):
	def test_one_row_per_official_source_and_no_fetch(self) -> None:
		self.assertEqual(
			[spec.source for spec in SOURCES],
			[
				"Official Gazette",
				"NWPC wage orders",
				"DOLE labor advisories",
				"SSS",
				"PhilHealth",
				"Pag-IBIG",
				"BIR",
				"Agency due-date notices",
			],
		)
		urls = {spec.source: spec.url for spec in SOURCES}
		self.assertEqual(urls["Official Gazette"], "https://www.officialgazette.gov.ph/")
		self.assertEqual(urls["NWPC wage orders"], "https://nwpc.dole.gov.ph/")
		self.assertEqual(urls["DOLE labor advisories"], "https://www.dole.gov.ph/")
		self.assertEqual(urls["SSS"], "https://www.sss.gov.ph/sss-contribution-table/")
		self.assertEqual(urls["PhilHealth"], "https://www.philhealth.gov.ph/advisories/")
		self.assertEqual(urls["Pag-IBIG"], "https://www.pagibigfund.gov.ph/")
		self.assertEqual(urls["BIR"], "https://www.bir.gov.ph/")
		self.assertIn("My.SSS", urls["Agency due-date notices"])
		self.assertIn("eBIRForms", urls["Agency due-date notices"])
		previous = baseline_previous()
		self.assertEqual(previous["SSS"], SSS_CIRCULAR_REF)
		self.assertEqual(previous["PhilHealth"], PHILHEALTH_ADVISORY_REF)
		self.assertEqual(previous["Pag-IBIG"], PAGIBIG_CIRCULAR_REF)
		self.assertIn(BIR_WHT_REF, previous["BIR"])
		self.assertIn(BASKET_REF, previous["BIR"])
		self.assertIn(DE_MINIMIS_REF, previous["BIR"])
		for source in (
			"Official Gazette",
			"NWPC wage orders",
			"DOLE labor advisories",
			"Agency due-date notices",
		):
			self.assertEqual(previous[source], "")
		for name in ("advisory.py", "advisory_desk.py"):
			path = os.path.join(ROOT, "nexthrph", name)
			with open(path, encoding="utf-8") as handle:
				tree = ast.parse(handle.read())
			imported = [
				alias.name
				for node in ast.walk(tree)
				if isinstance(node, ast.Import)
				for alias in node.names
			]
			imported += [
				node.module
				for node in ast.walk(tree)
				if isinstance(node, ast.ImportFrom) and node.module
			]
			for blocked in ("requests", "urllib", "httpx", "selenium"):
				self.assertNotIn(blocked, imported)

	def test_doctype_fields_match_the_runbook(self) -> None:
		parent = _doctype("statutory_advisory_check")
		child = _doctype("statutory_advisory_source")
		self.assertEqual(parent["name"], "Statutory Advisory Check")
		self.assertEqual(parent["allow_auto_repeat"], 1)
		self.assertEqual(parent["is_submittable"], 1)
		parent_fields = {row["fieldname"] for row in parent["fields"]}
		for fieldname in (
			"run_type",
			"payroll_month",
			"opened_on",
			"status",
			"sources",
			"prepared_by",
			"approved_by",
			"first_open_period",
		):
			self.assertIn(fieldname, parent_fields)
		status = next(row for row in parent["fields"] if row["fieldname"] == "status")
		self.assertEqual(
			status["options"].split("\n"),
			["Draft", "In review", "No change", "Change pending", "Applied"],
		)
		run_type = next(row for row in parent["fields"] if row["fieldname"] == "run_type")
		self.assertEqual(
			run_type["options"].split("\n"),
			["Monthly", "Year-turn", "Out of cycle"],
		)
		child_fields = {row["fieldname"] for row in child["fields"]}
		self.assertEqual(
			child_fields,
			{
				"source",
				"url",
				"tables",
				"previous_issuance",
				"issuance_seen",
				"result",
				"effectivity",
				"attachment",
				"objects_updated",
			},
		)
		result = next(row for row in child["fields"] if row["fieldname"] == "result")
		self.assertEqual(result["options"].split("\n"), ["Not opened", "No change", "Change"])


def _doctype(folder: str) -> dict:
	path = os.path.join(
		ROOT,
		"nexthrph",
		"nexthr_ph",
		"doctype",
		folder,
		f"{folder}.json",
	)
	with open(path, encoding="utf-8") as handle:
		return json.load(handle)


class ScheduleTests(unittest.TestCase):
	def test_monthly_payroll_month_is_next_month_on_or_after_the_20th(self) -> None:
		self.assertEqual(payroll_month_for(MONTHLY, date(2026, 12, 20)), date(2027, 1, 1))
		self.assertEqual(payroll_month_for(MONTHLY, date(2026, 12, 22)), date(2027, 1, 1))
		self.assertEqual(payroll_month_for(MONTHLY, date(2027, 1, 5)), date(2027, 1, 1))
		self.assertEqual(payroll_month_for(MONTHLY, date(2027, 1, 19)), date(2027, 1, 1))
		self.assertEqual(payroll_month_for(MONTHLY, date(2027, 1, 20)), date(2027, 2, 1))

	def test_year_turn_and_out_of_cycle_use_the_opened_month(self) -> None:
		self.assertEqual(payroll_month_for(YEAR_TURN, date(2026, 12, 14)), date(2026, 12, 1))
		self.assertEqual(payroll_month_for(YEAR_TURN, date(2027, 1, 4)), date(2027, 1, 1))
		self.assertEqual(payroll_month_for(OUT_OF_CYCLE, date(2026, 7, 3)), date(2026, 7, 1))

	def test_scheduled_days_are_the_20th_and_december_january_mondays(self) -> None:
		self.assertTrue(is_scheduled_open(MONTHLY, date(2026, 12, 20)))
		self.assertFalse(is_scheduled_open(MONTHLY, date(2026, 12, 21)))
		monday = date(2026, 12, 14)
		self.assertEqual(monday.weekday(), 0)
		self.assertTrue(is_scheduled_open(YEAR_TURN, monday))
		self.assertFalse(is_scheduled_open(YEAR_TURN, date(2026, 12, 15)))
		self.assertFalse(is_scheduled_open(YEAR_TURN, date(2027, 2, 1)))
		self.assertFalse(is_scheduled_open(OUT_OF_CYCLE, date(2026, 12, 20)))

	def test_auto_repeat_plans_do_not_submit_on_creation(self) -> None:
		today = date(2026, 12, 12)
		plans = {plan.run_type: plan for plan in auto_repeat_plans(today)}
		monthly = plans[MONTHLY]
		weekly = plans[YEAR_TURN]
		self.assertFalse(monthly.submit_on_creation)
		self.assertFalse(weekly.submit_on_creation)
		self.assertEqual(monthly.frequency, "Monthly")
		self.assertEqual(monthly.repeat_on_day, 20)
		self.assertIsNone(monthly.end_date)
		self.assertEqual(monthly.next_schedule_date, date(2026, 12, 20))
		self.assertEqual(weekly.frequency, "Weekly")
		self.assertEqual(weekly.repeat_on_weekday, "Monday")
		self.assertEqual(weekly.start_date, date(2026, 12, 1))
		self.assertEqual(weekly.end_date, date(2027, 1, 31))
		self.assertEqual(weekly.next_schedule_date, date(2026, 12, 14))
		self.assertEqual(weekly.next_schedule_date.weekday(), 0)

	def test_year_turn_window_rolls_after_january(self) -> None:
		start, end, opening = year_turn_plan_dates(date(2027, 2, 2))
		self.assertEqual(start, date(2027, 12, 1))
		self.assertEqual(end, date(2028, 1, 31))
		self.assertEqual(opening, next_year_turn_open(date(2027, 12, 1)))
		self.assertEqual(opening.month, 12)
		self.assertGreater(end, date(2027, 1, 31))
		rolled_start, rolled_end, _rolled_open = year_turn_plan_dates(date(2027, 1, 31))
		self.assertGreater(rolled_end, date(2027, 1, 31))
		self.assertGreaterEqual(rolled_start, date(2027, 12, 1))

	def test_pin_moves_off_today_once_the_run_exists(self) -> None:
		twentieth = date(2026, 12, 20)
		self.assertEqual(pin_target(MONTHLY, twentieth, opened_today=False), twentieth)
		self.assertEqual(pin_target(MONTHLY, twentieth, opened_today=True), date(2027, 1, 20))
		self.assertEqual(
			pin_target(MONTHLY, date(2026, 12, 12), opened_today=False),
			date(2026, 12, 20),
		)
		monday = date(2026, 12, 14)
		self.assertEqual(pin_target(YEAR_TURN, monday, opened_today=False), monday)
		following = pin_target(YEAR_TURN, monday, opened_today=True)
		self.assertEqual(following, monday + timedelta(days=7))
		self.assertTrue(is_scheduled_open(YEAR_TURN, following))

	def test_a_manual_run_does_not_count_as_the_shared_scheduled_copy(self) -> None:
		repeat = "PH Monthly statutory advisory"
		self.assertTrue(is_this_repeats_copy(repeat, repeat))
		self.assertEqual(shared_copy_status(repeat, "", repeat), "linked")
		self.assertEqual(shared_copy_status("", "", repeat), "adopt")
		self.assertEqual(shared_copy_status(None, None, repeat), "adopt")
		self.assertEqual(shared_copy_status("", "Acme", repeat), "manual")
		self.assertEqual(shared_copy_status("PH Year-turn statutory advisory", "", repeat), "manual")
		opened = date(2026, 12, 20)
		january = date(2027, 1, 1)
		linked = OpenedRun("linked", auto_repeat=repeat, payroll_month=january)
		blank = OpenedRun("blank", payroll_month=january)
		other = OpenedRun("other", payroll_month=january)
		company = OpenedRun("acme", company="Acme", payroll_month=january)
		wrong_month = OpenedRun("december", payroll_month=date(2026, 12, 1))
		already, claim = shared_open_decision(
			[linked, blank, other],
			run_type=MONTHLY,
			opened_on=opened,
			repeat_name=repeat,
		)
		self.assertTrue(already)
		self.assertIsNone(claim)
		already, claim = shared_open_decision(
			[wrong_month, blank, other, company],
			run_type=MONTHLY,
			opened_on=opened,
			repeat_name=repeat,
		)
		self.assertTrue(already)
		self.assertEqual(claim, "blank")
		catchup = OpenedRun("catchup", payroll_month=date(2027, 1, 1))
		already, claim = shared_open_decision(
			[catchup],
			run_type=MONTHLY,
			opened_on=date(2027, 1, 5),
			repeat_name=repeat,
		)
		self.assertFalse(already)
		self.assertIsNone(claim)


class ValidationTests(unittest.TestCase):
	def test_template_stays_draft_with_every_source(self) -> None:
		template = template_run(MONTHLY)
		self.assertEqual(validate_run(template), [])
		self.assertEqual(len(template.sources), len(SOURCES))
		self.assertTrue(all(row.result == NOT_OPENED for row in template.sources))
		advanced = AdvisoryRun(
			run_type=MONTHLY,
			status=IN_REVIEW,
			is_template=True,
			sources=seed_sources(),
		)
		self.assertIn("template stays Draft", validate_run(advanced)[0])

	def test_not_opened_cannot_leave_draft(self) -> None:
		run = _no_change_run(status=IN_REVIEW)
		sources = list(run.sources)
		sources[0] = _row(sources[0].source)
		run = AdvisoryRun(
			run_type=run.run_type,
			status=IN_REVIEW,
			payroll_month=run.payroll_month,
			opened_on=run.opened_on,
			company=run.company,
			prepared_by=OFFICER,
			sources=tuple(sources),
		)
		errors = validate_run(run, baseline_previous())
		self.assertTrue(any("Not opened" in error for error in errors))

	def test_no_change_and_change_need_the_issuance_and_the_file(self) -> None:
		bare = _no_change_run(
			sources=tuple(_row(spec.source, result=RESULT_NO_CHANGE) for spec in SOURCES)
		)
		errors = validate_run(bare, baseline_previous())
		self.assertTrue(any("issuance number" in error for error in errors))
		self.assertTrue(any("attach" in error for error in errors))

	def test_change_needs_effectivity_and_the_object_that_changed(self) -> None:
		sources = [_done(spec.source) for spec in SOURCES]
		sources[3] = _done(
			"SSS",
			result=RESULT_CHANGE,
			effectivity=None,
			objects_updated="",
		)
		run = _no_change_run(status=CHANGE_PENDING, sources=tuple(sources))
		errors = validate_run(run, baseline_previous())
		self.assertTrue(any("effectivity" in error for error in errors))
		self.assertTrue(any("object" in error.lower() or "updated" in error.lower() for error in errors))

	def test_status_must_match_the_rows(self) -> None:
		mixed = list(_no_change_run().sources)
		mixed[3] = _done(
			"SSS",
			result=RESULT_CHANGE,
			effectivity=date(2027, 1, 1),
			objects_updated="PH SSS Contribution Schedule",
		)
		no_change = _no_change_run(sources=tuple(mixed))
		self.assertTrue(
			any("every source row" in error for error in validate_run(no_change, baseline_previous()))
		)
		applied = _no_change_run(
			status=APPLIED,
			first_open_period=date(2027, 1, 1),
			sources=tuple(mixed),
		)
		self.assertEqual(validate_run(applied, baseline_previous()), [])
		empty_change = _no_change_run(status=APPLIED, first_open_period=date(2027, 1, 1))
		self.assertTrue(
			any("at least one Change" in error for error in validate_run(empty_change, baseline_previous()))
		)

	def test_reviewer_is_a_different_user(self) -> None:
		same = _no_change_run(approved_by=OFFICER)
		errors = validate_run(same, baseline_previous())
		self.assertTrue(any("different user" in error for error in errors))
		distinct = _no_change_run()
		self.assertEqual(validate_run(distinct, baseline_previous()), [])
		claimed = assign_actors(
			_no_change_run(status=APPLIED, prepared_by="", approved_by=""),
			REVIEWER,
			claim_preparer=False,
			claim_approver=True,
		)
		self.assertEqual(claimed.approved_by, REVIEWER)

	def test_copy_forward_stops_when_previous_does_not_match(self) -> None:
		last = tuple(
			_done(spec.source, issuance_seen=f"Seen {spec.source}") for spec in SOURCES
		)
		expected = previous_from_approved(last)
		self.assertEqual(expected["SSS"], "Seen SSS")
		run = with_previous(_no_change_run(), expected)
		self.assertEqual(validate_run(run, expected), [])
		stale = _no_change_run()
		errors = validate_run(stale, expected)
		self.assertTrue(any("copy-forward" in error for error in errors))
		self.assertTrue(any("Seen SSS" in error for error in errors))

	def test_year_turn_is_december_and_january_and_out_of_cycle_is_not(self) -> None:
		july = _no_change_run(run_type=YEAR_TURN, opened_on=date(2027, 7, 6))
		self.assertTrue(any("1 December" in error for error in validate_run(july, baseline_previous())))
		notice = _no_change_run(
			run_type=OUT_OF_CYCLE,
			opened_on=date(2027, 7, 6),
			payroll_month=date(2027, 7, 1),
		)
		self.assertEqual(validate_run(notice, baseline_previous()), [])

	def test_out_of_cycle_month_follows_the_earliest_effectivity(self) -> None:
		sources = [_done(spec.source) for spec in SOURCES]
		sources[3] = _done(
			"SSS",
			result=RESULT_CHANGE,
			effectivity=date(2027, 2, 1),
			objects_updated="PH SSS Contribution Schedule",
		)
		run = _no_change_run(
			run_type=OUT_OF_CYCLE,
			status=CHANGE_PENDING,
			payroll_month=date(2027, 1, 1),
			opened_on=date(2027, 1, 15),
			first_open_period=date(2027, 2, 1),
			sources=tuple(sources),
		)
		errors = validate_run(run, baseline_previous())
		self.assertTrue(any("February 2027" in error for error in errors))

	def test_a_change_needs_a_company_even_while_draft(self) -> None:
		unassigned = AdvisoryRun(
			run_type=MONTHLY,
			status=DRAFT,
			payroll_month=date(2027, 2, 1),
			opened_on=date(2027, 1, 20),
			sources=seed_sources(),
		)
		self.assertEqual(validate_run(unassigned, baseline_previous()), [])
		sources = list(seed_sources())
		sources[3] = _done(
			"SSS",
			result=RESULT_CHANGE,
			effectivity=date(2027, 2, 1),
			objects_updated="PH SSS Contribution Schedule",
		)
		changed = AdvisoryRun(
			run_type=MONTHLY,
			status=DRAFT,
			payroll_month=date(2027, 2, 1),
			opened_on=date(2027, 1, 20),
			sources=tuple(sources),
		)
		errors = validate_run(changed, baseline_previous())
		self.assertTrue(any("Set the company" in error for error in errors))


class PayrollGateTests(unittest.TestCase):
	def _monthly(self, status: str, month: date = date(2027, 2, 1)) -> LinkedCheck:
		return LinkedCheck(
			name="PH-SAC-Monthly-00001",
			company="Acme",
			run_type=MONTHLY,
			payroll_month=month,
			status=status,
		)

	def test_first_payroll_waits_until_the_monthly_run_is_approved(self) -> None:
		start = date(2027, 2, 1)
		end = date(2027, 2, 15)
		common = dict(
			company="Acme",
			start_date=start,
			end_date=end,
			submitted_starts=[],
			year_turn=[],
			open_effectivities=[],
		)
		self.assertIn("waits", payroll_submit_block(linked=None, **common))
		for status in (DRAFT, IN_REVIEW, CHANGE_PENDING):
			message = payroll_submit_block(linked=self._monthly(status), **common)
			self.assertIn("still", message)
			self.assertIn(status, message)
		for status in (STATUS_NO_CHANGE, APPLIED):
			self.assertIsNone(payroll_submit_block(linked=self._monthly(status), **common))

	def test_later_payroll_in_the_month_can_omit_the_link(self) -> None:
		message = payroll_submit_block(
			company="Acme",
			start_date=date(2027, 2, 16),
			end_date=date(2027, 2, 28),
			linked=None,
			submitted_starts=[date(2027, 2, 1)],
			year_turn=[],
			open_effectivities=[],
		)
		self.assertIsNone(message)
		waiting = payroll_submit_block(
			company="Acme",
			start_date=date(2027, 2, 16),
			end_date=date(2027, 2, 28),
			linked=self._monthly(DRAFT),
			submitted_starts=[date(2027, 2, 1)],
			year_turn=[],
			open_effectivities=[],
		)
		self.assertIn("still Draft", waiting)

	def test_first_payroll_does_not_accept_another_company_or_month(self) -> None:
		start = date(2027, 2, 1)
		end = date(2027, 2, 15)
		other_company = LinkedCheck(
			name="PH-SAC-Monthly-00002",
			company="Other",
			run_type=MONTHLY,
			payroll_month=start,
			status=STATUS_NO_CHANGE,
		)
		self.assertIn(
			"Other",
			payroll_submit_block(
				company="Acme",
				start_date=start,
				end_date=end,
				linked=other_company,
				submitted_starts=[],
				year_turn=[],
				open_effectivities=[],
			),
		)
		wrong_month = self._monthly(STATUS_NO_CHANGE, date(2027, 3, 1))
		self.assertIn(
			"March 2027",
			payroll_submit_block(
				company="Acme",
				start_date=start,
				end_date=end,
				linked=wrong_month,
				submitted_starts=[],
				year_turn=[],
				open_effectivities=[],
			),
		)

	def test_december_and_january_also_wait_for_year_turn(self) -> None:
		start = date(2027, 1, 1)
		end = date(2027, 1, 15)
		linked = self._monthly(APPLIED, date(2027, 1, 1))
		missing = payroll_submit_block(
			company="Acme",
			start_date=start,
			end_date=end,
			linked=linked,
			submitted_starts=[],
			year_turn=[],
			open_effectivities=[],
		)
		self.assertIn("Year-turn", missing)
		open_run = YearTurnCheck("PH-SAC-Year-turn-00001", DRAFT, date(2027, 1, 1))
		still_open = payroll_submit_block(
			company="Acme",
			start_date=start,
			end_date=end,
			linked=linked,
			submitted_starts=[],
			year_turn=[open_run],
			open_effectivities=[],
		)
		self.assertIn("still Draft", still_open)
		approved = YearTurnCheck("PH-SAC-Year-turn-00002", STATUS_NO_CHANGE, date(2027, 1, 1))
		self.assertIsNone(
			payroll_submit_block(
				company="Acme",
				start_date=start,
				end_date=end,
				linked=linked,
				submitted_starts=[],
				year_turn=[approved],
				open_effectivities=[],
			)
		)

	def test_a_change_inside_the_period_waits_and_a_january_change_does_not_block_december(self) -> None:
		december = payroll_submit_block(
			company="Acme",
			start_date=date(2026, 12, 16),
			end_date=date(2026, 12, 31),
			linked=None,
			submitted_starts=[date(2026, 12, 1)],
			year_turn=[YearTurnCheck("YT", APPLIED, date(2026, 12, 1))],
			open_effectivities=[
				OpenEffectivity("OC", CHANGE_PENDING, date(2027, 1, 1)),
			],
		)
		self.assertIsNone(december)
		blocked = payroll_submit_block(
			company="Acme",
			start_date=date(2027, 1, 1),
			end_date=date(2027, 1, 15),
			linked=self._monthly(APPLIED, date(2027, 1, 1)),
			submitted_starts=[],
			year_turn=[YearTurnCheck("YT", APPLIED, date(2027, 1, 1))],
			open_effectivities=[
				OpenEffectivity("OC", CHANGE_PENDING, date(2027, 1, 1)),
			],
		)
		self.assertIn("2027-01-01", blocked)
		self.assertIn("Change pending", blocked)

	def test_a_cancelled_run_does_not_clear_or_hold_payroll(self) -> None:
		start = date(2027, 2, 1)
		end = date(2027, 2, 15)
		cancelled = LinkedCheck(
			name="PH-SAC-Monthly-00009",
			company="Acme",
			run_type=MONTHLY,
			payroll_month=start,
			status=STATUS_NO_CHANGE,
			cancelled=True,
		)
		first = payroll_submit_block(
			company="Acme",
			start_date=start,
			end_date=end,
			linked=cancelled,
			submitted_starts=[],
			year_turn=[],
			open_effectivities=[],
		)
		self.assertIn("cancelled", first)
		cancelled_draft = LinkedCheck(
			name="PH-SAC-Monthly-00010",
			company="Acme",
			run_type=MONTHLY,
			payroll_month=start,
			status=DRAFT,
			cancelled=True,
		)
		later = payroll_submit_block(
			company="Acme",
			start_date=date(2027, 2, 16),
			end_date=date(2027, 2, 28),
			linked=cancelled_draft,
			submitted_starts=[start],
			year_turn=[],
			open_effectivities=[],
		)
		self.assertIsNone(later)
		january = date(2027, 1, 1)
		linked = self._monthly(APPLIED, january)
		cancelled_open = YearTurnCheck("PH-SAC-Year-turn-00009", DRAFT, january, cancelled=True)
		cancelled_approved = YearTurnCheck(
			"PH-SAC-Year-turn-00008", STATUS_NO_CHANGE, january, cancelled=True
		)
		still_waiting = payroll_submit_block(
			company="Acme",
			start_date=january,
			end_date=date(2027, 1, 15),
			linked=linked,
			submitted_starts=[],
			year_turn=[cancelled_approved, cancelled_open],
			open_effectivities=[],
		)
		self.assertIn("approved Year-turn", still_waiting)
		live = YearTurnCheck("PH-SAC-Year-turn-00002", STATUS_NO_CHANGE, january)
		self.assertIsNone(
			payroll_submit_block(
				company="Acme",
				start_date=january,
				end_date=date(2027, 1, 15),
				linked=linked,
				submitted_starts=[],
				year_turn=[cancelled_open, live],
				open_effectivities=[],
			)
		)

	def test_an_unassigned_change_blocks_every_company(self) -> None:
		self.assertTrue(change_blocks_payroll("", "Acme"))
		self.assertTrue(change_blocks_payroll(None, "Other"))
		self.assertTrue(change_blocks_payroll("Acme", "Acme"))
		self.assertFalse(change_blocks_payroll("Acme", "Other"))


class FixtureTests(unittest.TestCase):
	def test_payroll_link_notifications_and_workflow(self) -> None:
		fields = _load("01_custom_field.json")
		link = next(row for row in fields if row["fieldname"] == "advisory_check")
		self.assertEqual(link["dt"], "Payroll Entry")
		self.assertEqual(link["options"], "Statutory Advisory Check")
		notes = {row["name"]: row for row in _load("07_notification.json")}
		opened = notes["PH Statutory advisory check opened"]
		self.assertEqual(opened["event"], "New")
		self.assertEqual(opened["document_type"], "Statutory Advisory Check")
		self.assertEqual(opened["recipients"][0]["receiver_by_role"], "HR User")
		self.assertIn("not doc.is_template", opened["condition"])
		pending = notes["PH Statutory advisory change pending"]
		self.assertEqual(pending["event"], "Value Change")
		self.assertEqual(pending["value_changed"], "status")
		self.assertEqual(pending["recipients"][0]["receiver_by_role"], "HR Manager")
		workflow = next(
			row for row in _load("10_workflow.json") if row["name"] == "PH Statutory Advisory Check"
		)
		self.assertEqual(workflow["is_active"], 1)
		self.assertEqual(workflow["document_type"], "Statutory Advisory Check")
		self.assertEqual(workflow["workflow_state_field"], "status")
		approvals = [
			row
			for row in workflow["transitions"]
			if row["action"] in ("PH Approve No Change", "PH Mark Applied", "PH Mark Change Pending")
		]
		self.assertEqual({row["allowed"] for row in approvals}, {"HR Manager"})
		self.assertTrue(all(row["allow_self_approval"] == 0 for row in approvals))
		prepare = next(
			row for row in workflow["transitions"] if row["action"] == "PH Send Advisory for Review"
		)
		self.assertEqual(prepare["allowed"], "HR User")
		states = {row["state"]: row["doc_status"] for row in workflow["states"]}
		self.assertEqual(states["No change"], "1")
		self.assertEqual(states["Applied"], "1")
		self.assertEqual(states["Draft"], "0")
		self.assertEqual(states["Change pending"], "0")
		with open(os.path.join(ROOT, "nexthrph", "hooks.py"), encoding="utf-8") as handle:
			hooks = handle.read()
		self.assertIn("nexthrph.advisory_desk.before_payroll_submit", hooks)
		self.assertIn("nexthrph.advisory_desk.maintain_auto_repeats", hooks)


if __name__ == "__main__":
	unittest.main()
