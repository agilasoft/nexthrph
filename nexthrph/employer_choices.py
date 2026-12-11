"""Employer choices O1–O24, stored as Company fields and readable without a site.

Defaults are the package defaults. A blank select is a choice the package leaves
open. The de minimis regulation reference is the revenue regulation transcribed
into the ceiling fields. The peso ceilings themselves are Company fields.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


PRIOR_TAXABLE = "2316 taxable line"
PRIOR_GROSS = "Gross compensation"
SIL_ANNIVERSARY = "Anniversary grant"
SIL_PROPORTIONATE = "Proportionate"
TAX_METHOD_SLAB = "Slab plus true-up"
TAX_METHOD_FREQUENCY = "Frequency table"
PHILHEALTH_FULL_MONTH = "Full monthly basic"
PHILHEALTH_GUIDE = "Method stated in the employer guide"
STATUTORY_SECOND_CUTOFF = "Second cutoff"
STATUTORY_SPLIT = "50/50"
PAYROLL_ATTENDANCE = "Attendance"
PAYROLL_LEAVE = "Leave"
SIL_STANDALONE = "SIL stands alone"
SIL_VIA_VACATION = "VL of at least five days"
# Same yield order as net_pay.cap_negative_net_pay and the README: other deductions,
# then the company loan, then the Pag-IBIG loan, then the SSS loan. Statutory stays.
LOAN_SHORTFALL_ORDER = (
	"Other deductions, then the company loan, then Pag-IBIG loan, then SSS loan"
)


class ChoiceRequired(ValueError):
	"""An open employer choice is still blank."""


class TaxAgentSignoffMissing(ValueError):
	"""The go-live sign-off control is unsigned."""


@dataclass(frozen=True)
class Choice:
	fieldname: str
	fieldtype: str
	label: str
	default: object
	description: str
	options: str | None = None
	non_negative: bool = False


@dataclass(frozen=True)
class TaxAgentSignoff:
	"""A recorded acceptance. It is a control, and it is not a legal opinion."""

	agent_name: str | None
	signed_on: date | None
	accepted: bool
	method: str


CHOICES: tuple[Choice, ...] = (
	Choice(
		"o1_cutoff_pattern",
		"Data",
		"Cutoff Pattern",
		"1-15 and 16-end",
		"O1. Covered staff use a 1st-15th cutoff and a 16th-end cutoff.",
	),
	Choice(
		"o1_first_pay_day",
		"Int",
		"First Cutoff Paid On or Before (Day)",
		20,
		"O1. The 1st-15th cutoff is paid on or before this day of the same month.",
		non_negative=True,
	),
	Choice(
		"o1_second_pay_day",
		"Int",
		"Second Cutoff Paid On or Before (Day)",
		5,
		"O1. The 16th-end cutoff is paid on or before this day of the next month.",
		non_negative=True,
	),
	Choice(
		"o1_covered_frequency",
		"Select",
		"Covered Staff Payroll Frequency",
		"Bimonthly",
		"O1. Frappe Bimonthly means twice a month. Fortnightly is a different cycle.",
		options="Bimonthly\nMonthly",
	),
	Choice(
		"o1_managerial_frequency",
		"Select",
		"Managerial Payroll Frequency",
		"Monthly",
		"O1. Monthly payroll is for employees whose Article 82 tests are filled in.",
		options="Monthly\nBimonthly",
	),
	Choice(
		"o2_daily_paid_in_use",
		"Check",
		"Daily-Paid Population Named",
		False,
		"O2. Leave unchecked until the employer names who is daily-paid. No daily-paid structure is created while this is off.",
	),
	Choice(
		"o3_regions",
		"Data",
		"Go-Live Regions",
		None,
		"O3. Name the wage regions in the first go-live. Blank means none are assumed.",
	),
	Choice(
		"o4_compressed_workweek",
		"Check",
		"Compressed Workweek",
		False,
		"O4. Off means an ordinary eight-hour day. Hours beyond eight are overtime until a compressed-workweek advisory is on file.",
	),
	Choice(
		"o4_rest_day_pattern",
		"Data",
		"Rest Day Pattern",
		"Fixed weekly off",
		"O4. The ordinary shift uses one fixed weekly off. Weekly offs are named by the establishment.",
	),
	Choice(
		"o5_tardiness_deduction",
		"Check",
		"Tardiness Deduction",
		False,
		"O5. Off means monthly-paid staff have no tardiness deduction until a policy is written.",
	),
	Choice(
		"o6_payroll_input",
		"Select",
		"Payroll Input",
		None,
		"O6. Attendance or leave. The package does not pick one. Leave this blank until the employer chooses.",
		options="\nAttendance\nLeave",
	),
	Choice(
		"o7_allowance_list_signed",
		"Check",
		"Allowance List Signed",
		False,
		"O7. Off means structures carry basic and withholding only. The taxable allowance component stays disabled.",
	),
	Choice(
		"o8_de_minimis_rr_ref",
		"Data",
		"De Minimis Revenue Regulation",
		"RR No. 29-2025 (27 October 2025)",
		"O8. RR No. 29-2025, dated 27 October 2025, is the regulation transcribed into the de minimis ceilings.",
	),
	Choice(
		"o9_sil_vehicle",
		"Select",
		"Service Incentive Leave Vehicle",
		None,
		"O9. SIL on its own, or vacation leave of at least five days. Neither is allocated until this is chosen.",
		options="\nSIL stands alone\nVL of at least five days",
	),
	Choice(
		"sil_accrual",
		"Select",
		"Service Incentive Leave Accrual",
		SIL_ANNIVERSARY,
		"Anniversary grant follows the leave type: five days after 365 days of service. Proportionate uses months in the year divided by 12, times five, plus unused prior-year leave on separation.",
		options="Anniversary grant\nProportionate",
	),
	Choice(
		"o10_policy_leave_signed",
		"Check",
		"Policy Leave Signed",
		False,
		"O10. Off means no policy-leave days and no leave policy balances.",
	),
	Choice(
		"o11_thirteenth_for_managerial",
		"Check",
		"13th Month for Managerial Staff",
		False,
		"O11. Off means mandatory 13th-month pay is rank-and-file only.",
	),
	Choice(
		"o11_thirteenth_release",
		"Select",
		"13th Month Release",
		"Single December release",
		"O11. One release in December. The pay date is on or before 24 December.",
		options="Single December release\nHalf before school opening and half by 24 December\nCBA schedule",
	),
	Choice(
		"o11_thirteenth_includes_cola",
		"Check",
		"13th Month Includes COLA",
		False,
		"O11. Off means COLA stays outside 13th-month basic unless a wage order integrates it.",
	),
	Choice(
		"o12_tax_method",
		"Select",
		"Withholding Method",
		TAX_METHOD_SLAB,
		"O12. Slab plus a year-end true-up is the package method. Frequency-table withholding is the other choice. Go-live still needs the tax-agent sign-off.",
		options="Slab plus true-up\nFrequency table",
	),
	Choice(
		"tax_agent_name",
		"Data",
		"Tax Agent Name",
		None,
		"O12. The person who accepted the withholding method in writing. Blank until that acceptance is on file.",
	),
	Choice(
		"tax_agent_signed_on",
		"Date",
		"Tax Agent Signed On",
		None,
		"O12. Date of the written acceptance. Blank until the acceptance is on file.",
	),
	Choice(
		"tax_agent_accepted",
		"Check",
		"Tax Agent Accepted Withholding Method",
		False,
		"O12 control. Check this only after the named tax agent has accepted the method in writing. A checked box records the sign-off. Lawfulness of the method is outside this check.",
	),
	Choice(
		"o13_philhealth_partial_month",
		"Select",
		"PhilHealth on a Partial Month",
		PHILHEALTH_FULL_MONTH,
		"O13. Full monthly basic, bounded by the transcribed floor and ceiling. Payment days do not reduce it.",
		options="Full monthly basic\nMethod stated in the employer guide",
	),
	Choice(
		"o15_mwe_list_signed",
		"Check",
		"Minimum Wage Earner List Signed",
		False,
		"O15. Off means nobody is flagged as a minimum wage earner until HR lists them against the wage order.",
	),
	Choice(
		"o16_loan_shortfall_order",
		"Data",
		"Loan Shortfall Order",
		LOAN_SHORTFALL_ORDER,
		"O16. Statutory tax and contributions stay. Other deductions, then the company loan, then Pag-IBIG loan, then SSS loan yield.",
	),
	Choice(
		"o17_final_pay_deduction_rule",
		"Data",
		"Final Pay Deduction Rule",
		"Articles 113-116 only",
		"O17. Final pay takes only deductions Articles 113 to 116 allow.",
	),
	Choice(
		"o17_clearance_hold",
		"Check",
		"Clearance Holds Final Pay",
		False,
		"O17. Off means clearance does not move the 30-day final-pay date.",
	),
	Choice(
		"o18_bank_file",
		"Data",
		"Bank File",
		"Generic CSV only",
		"O18. The generic CSV is the file this app writes. A bank's own layout is attached as a specification before that bank's file is emitted.",
	),
	Choice(
		"o19_erpnext_posting",
		"Check",
		"ERPNext Posting",
		False,
		"O19. Off means salary components have no accounts and payroll does not post journals.",
	),
	Choice(
		"o20_maternity_differential_exempt",
		"Check",
		"Exempt from Maternity Salary Differential",
		False,
		"O20. Off means paid maternity leave continues at full pay. The SSS benefit is a company receipt.",
	),
	Choice(
		"o21_retirement_basis",
		"Data",
		"Retirement Basis",
		"RA 7641 minimum, entered",
		"O21. Retirement pay uses the RA 7641 minimum until a plan document is filed.",
	),
	Choice(
		"o22_service_charge_establishment",
		"Check",
		"Service Charge Establishment",
		False,
		"O22. Off means service charges are out of scope and no component is created.",
	),
	Choice(
		"statutory_cutoff",
		"Select",
		"Statutory Cutoff",
		STATUTORY_SECOND_CUTOFF,
		"Employee and employer statutory shares are booked in full on the second bimonthly cutoff. A 50/50 split is not calculated.",
		options="Second cutoff\n50/50",
	),
	Choice(
		"prior_employer_amount_basis",
		"Select",
		"Previous Employer Amount Used",
		PRIOR_TAXABLE,
		"Annualization and 2316 item 22 use the 2316 taxable compensation line. Gross compensation is a separate field and is used only when this is changed.",
		options="2316 taxable line\nGross compensation",
	),
	Choice(
		"o24_extracts_required_before_go_live",
		"Check",
		"Tax Base and Extracts Before Go-Live",
		True,
		"O24. Checked means the package sequence is in force: the tax-base adjustment and the filing extracts come before go-live. It records the sequence. It does not mean an extract has been filed.",
	),
)


# Choices that already live on Company or Employee fields created earlier.
EXISTING_DEFAULTS = {
	"eemr_factor": 365,
	"sss_compensation_includes_ot": False,
	"holiday_pay_covered": True,
	"nd_covered": True,
	"phic_equal_sharing": True,
}


OPEN_ITEMS = {
	"O1": (
		"o1_cutoff_pattern",
		"o1_first_pay_day",
		"o1_second_pay_day",
		"o1_covered_frequency",
		"o1_managerial_frequency",
	),
	"O2": ("eemr_factor", "o2_daily_paid_in_use"),
	"O3": ("o3_regions",),
	"O4": ("o4_compressed_workweek", "o4_rest_day_pattern"),
	"O5": ("o5_tardiness_deduction",),
	"O6": ("o6_payroll_input",),
	"O7": ("o7_allowance_list_signed",),
	"O8": ("o8_de_minimis_rr_ref",),
	"O9": ("o9_sil_vehicle", "sil_accrual"),
	"O10": ("o10_policy_leave_signed",),
	"O11": (
		"o11_thirteenth_for_managerial",
		"o11_thirteenth_release",
		"o11_thirteenth_includes_cola",
	),
	"O12": ("o12_tax_method", "tax_agent_name", "tax_agent_signed_on", "tax_agent_accepted"),
	"O13": ("o13_philhealth_partial_month",),
	"O14": ("sss_compensation_includes_ot",),
	"O15": ("o15_mwe_list_signed",),
	"O16": ("o16_loan_shortfall_order",),
	"O17": ("o17_final_pay_deduction_rule", "o17_clearance_hold"),
	"O18": ("o18_bank_file",),
	"O19": ("o19_erpnext_posting",),
	"O20": ("o20_maternity_differential_exempt",),
	"O21": ("o21_retirement_basis",),
	"O22": ("o22_service_charge_establishment",),
	"O23": ("holiday_pay_covered", "nd_covered"),
	"O24": ("o24_extracts_required_before_go_live",),
}


def frappe_default(choice: Choice) -> str | None:
	"""Value stored on the Custom Field. None means the field ships with no default."""
	if choice.default is None:
		return None
	if choice.fieldtype == "Check":
		return "1" if choice.default else "0"
	return str(choice.default)


def company_choice_field_specs() -> list[dict]:
	specs: list[dict] = [
		{
			"fieldname": "employer_choices_section",
			"fieldtype": "Section Break",
			"label": "Employer Choices",
			"description": (
				"O1 to O24. Defaults match the package. A blank select is still open. "
				"Statutory rates and de minimis ceilings on this company are the transcribed defaults."
			),
		}
	]
	for choice in CHOICES:
		spec: dict = {
			"fieldname": choice.fieldname,
			"fieldtype": choice.fieldtype,
			"label": choice.label,
			"description": choice.description,
		}
		if choice.options:
			spec["options"] = choice.options
		if choice.non_negative:
			spec["non_negative"] = 1
		encoded = frappe_default(choice)
		if encoded is not None:
			spec["default"] = encoded
		specs.append(spec)
	return specs


def package_defaults() -> dict:
	values = {choice.fieldname: choice.default for choice in CHOICES}
	values.update(EXISTING_DEFAULTS)
	return values


def merged_choices(overrides: dict | None = None) -> dict:
	"""Package defaults, with explicit overrides. None keeps the default."""
	merged = package_defaults()
	if not overrides:
		return merged
	for key, value in overrides.items():
		if key not in merged:
			raise KeyError(key)
		if value is None:
			continue
		merged[key] = value
	return merged


def require_payroll_input(value: object) -> str:
	"""O6. Attendance or leave must be chosen. There is no silent default."""
	if value not in (PAYROLL_ATTENDANCE, PAYROLL_LEAVE):
		raise ChoiceRequired(
			"O6 is unsigned. Choose Attendance or Leave before payroll uses an input method."
		)
	return str(value)


def require_sil_vehicle(value: object) -> str:
	"""O9. SIL is not allocated until the employer picks the vehicle."""
	if value not in (SIL_STANDALONE, SIL_VIA_VACATION):
		raise ChoiceRequired(
			"O9 is unsigned. Choose whether service incentive leave stands alone "
			"or vacation leave of at least five days is the vehicle. Neither is allocated until then."
		)
	return str(value)


def require_tax_agent_signoff(signoff: TaxAgentSignoff) -> TaxAgentSignoff:
	"""O12 control for go-live withholding.

	Passing it records that a name, a date, and an acceptance were entered.
	Lawfulness of slab-plus-true-up, or of the frequency tables, is outside this check.
	"""
	name = (signoff.agent_name or "").strip()
	if not name or signoff.signed_on is None or not signoff.accepted:
		raise TaxAgentSignoffMissing(
			"O12 is unsigned. Go-live withholding needs the tax agent's name, "
			"the date of the written acceptance, and the acceptance check. "
			"This control records that a sign-off was entered. "
			"Lawfulness of the method is outside this check."
		)
	if signoff.method not in (TAX_METHOD_SLAB, TAX_METHOD_FREQUENCY):
		raise TaxAgentSignoffMissing(
			"The sign-off needs the withholding method that was accepted: "
			"Slab plus true-up, or Frequency table."
		)
	return signoff


def signoff_from_policy(policy: dict) -> TaxAgentSignoff:
	signed = policy.get("tax_agent_signed_on")
	if isinstance(signed, str) and signed:
		year, month, day = signed.split("-")
		signed_on: date | None = date(int(year), int(month), int(day))
	elif isinstance(signed, date):
		signed_on = signed
	else:
		signed_on = None
	return TaxAgentSignoff(
		agent_name=policy.get("tax_agent_name"),
		signed_on=signed_on,
		accepted=bool(policy.get("tax_agent_accepted")),
		method=policy.get("o12_tax_method") or TAX_METHOD_SLAB,
	)


def assert_statutory_timing(timing: str) -> None:
	"""The package books the full monthly statutory amount on the second cutoff."""
	if timing == STATUTORY_SPLIT:
		raise NotImplementedError(
			"A 50/50 statutory split is not calculated here. "
			"Book it only after the two halves are shown to equal the monthly amount due."
		)
	if timing != STATUTORY_SECOND_CUTOFF:
		raise ValueError("Statutory timing must be Second cutoff or 50/50.")
