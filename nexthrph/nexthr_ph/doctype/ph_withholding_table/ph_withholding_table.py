import frappe
from frappe.model.document import Document


class PHWithholdingTable(Document):
	def validate(self) -> None:
		if self.standard_tax_exemption_amount:
			frappe.throw(
				"Standard Tax Exemption Amount stays 0. The first transcribed "
				"bracket is the zero-rate band. Filling the exemption with that "
				"threshold double-counts it."
			)
		if not self.brackets:
			return
		if not self.issuance_ref or not self.effective_from:
			frappe.throw(
				"Set the BIR issuance reference and effective date before saving "
				"withholding brackets. Copy both from bir.gov.ph."
			)
