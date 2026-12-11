import frappe
from frappe.model.document import Document


class PHFrequencyWithholdingTable(Document):
	def validate(self) -> None:
		if self.frequency not in ("Daily", "Weekly", "Semi-monthly", "Monthly"):
			frappe.throw("Frequency must be Daily, Weekly, Semi-monthly, or Monthly.")
		if not self.rows:
			return
		if not self.issuance_ref or not self.effective_from:
			frappe.throw(
				"Set the BIR issuance reference and effective date before saving "
				"frequency withholding rows. Copy both from bir.gov.ph."
			)
