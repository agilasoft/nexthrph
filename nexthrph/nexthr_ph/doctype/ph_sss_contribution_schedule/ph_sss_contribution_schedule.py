import frappe
from frappe.model.document import Document


class PHSSSContributionSchedule(Document):
	def validate(self) -> None:
		if not self.rows:
			return
		if not self.circular_ref or not self.effective_from:
			frappe.throw(
				"Set the SSS circular reference and effective date before saving "
				"contribution rows. Copy both from the schedule on sss.gov.ph."
			)
		for row in self.rows:
			if row.compensation_from is None or row.monthly_salary_credit is None:
				frappe.throw(
					"Each SSS row needs the compensation floor and monthly salary "
					"credit transcribed from the official schedule."
				)
			if row.employee_share is None or row.employer_share is None or row.ec is None:
				frappe.throw(
					"Each SSS row needs the employee share, employer share, and "
					"employer-only EC amount from the official schedule."
				)
