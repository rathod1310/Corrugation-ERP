import frappe
from frappe.model.document import Document


class MachineInterfaceLog(Document):
	@frappe.whitelist()
	def retry(self):
		from corrugation_erp.machine import process_log

		self.check_permission("write")
		if self.direction == "Machine to ERP" and self.status == "Failed":
			process_log(self)
		return self.status
