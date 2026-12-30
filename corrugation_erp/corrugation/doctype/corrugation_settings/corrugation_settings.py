import frappe
from frappe import _
from frappe.model.document import Document


class CorrugationSettings(Document):
	def validate(self):
		for field in ("reel_warehouse", "wip_warehouse", "fg_warehouse", "scrap_warehouse"):
			warehouse = self.get(field)
			if warehouse and frappe.db.get_value("Warehouse", warehouse, "company") != self.company:
				frappe.throw(_("Warehouse {0} does not belong to {1}").format(warehouse, self.company))
		if self.enforce_fifo_valuation and frappe.db.get_value("Company", self.company, "valuation_method") not in (None, "", "FIFO"):
			frappe.throw(_("Set the valuation method of company {0} to FIFO first").format(self.company))
