app_name = "nexthrph"
app_title = "NextHR Philippines"
app_publisher = "NextHR Philippines"
app_description = "Philippine HR and payroll configuration for Frappe HR"
app_email = "noreply@example.com"
app_license = "GPL-3.0-or-later"
required_apps = ["hrms"]

# JSON files in nexthrph/fixtures are imported on migrate, in filename order.
# They are intentionally not listed in `fixtures`, so `bench export-fixtures`
# cannot overwrite the committed records from an empty or partial site.

after_install = "nexthrph.install.after_install"
after_migrate = "nexthrph.advisory_desk.maintain_auto_repeats"

# Subtract employee statutory shares from the annual exemption, and refuse a
# negative net. Validation also writes the calculator lines. The class is
# imported only when Frappe loads a Salary Slip.
override_doctype_class = {
	"Salary Slip": "nexthrph.salary_slip_override.PhilippineSalarySlip",
}

doc_events = {
	"Salary Slip": {
		"before_submit": "nexthrph.salary_slip_override.before_submit",
	},
	"Payroll Entry": {
		"before_submit": [
			"nexthrph.advisory_desk.before_payroll_submit",
			"nexthrph.payroll_desk.before_payroll_submit",
		],
	},
	"Holiday List Assignment": {
		"validate": "nexthrph.holiday_desk.before_holiday_list_assignment",
	},
}

scheduler_events = {
	"daily": [
		"nexthrph.advisory_desk.maintain_auto_repeats",
	],
}
