import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from corrugation_erp.utils import cancel_linked, make_stock_entry, settings


class ProductionWastage(Document):
	def before_insert(self):
		self.stock_entry = None

	def validate(self):
		s = settings()
		if flt(self.input_kg) <= 0:
			frappe.throw(_("Stage input weight must be greater than zero"))
		rates = {r.scrap_item: flt(r.recovery_rate) for r in s.scrap_rates}
		self.total_kg = self.total_value = 0
		for d in self.items:
			if flt(d.weight_kg) <= 0:
				frappe.throw(_("Row {0}: weight must be greater than zero").format(d.idx))
			if d.scrap_item not in rates:
				frappe.throw(_("Row {0}: add a recovery rate for {1} in Corrugation Settings").format(d.idx, d.scrap_item))
			d.rate = rates[d.scrap_item]
			d.amount = flt(d.rate * d.weight_kg, 2)
			self.total_kg += flt(d.weight_kg)
			self.total_value += d.amount
		if self.total_kg > flt(self.input_kg):
			frappe.throw(_("Waste cannot exceed the stage input"))
		if not flt(self.target_percent) and self.workstation:
			self.target_percent = frappe.db.get_value("Workstation", self.workstation, "corr_wastage_target")
		self.wastage_percent = flt(100 * self.total_kg / flt(self.input_kg), 2)
		self.above_target = 1 if flt(self.target_percent) and self.wastage_percent > flt(self.target_percent) else 0
		if not self.above_target:
			self.closure_status = "Not Required"
		elif self.closure_status == "Not Required":
			self.closure_status = "Open"
			frappe.msgprint(
				_("Wastage {0}% is above the {1}% target. Record the root cause.").format(self.wastage_percent, self.target_percent),
				indicator="orange", alert=True,
			)

	def before_update_after_submit(self):
		if self.closure_status == "Closed" and self.above_target and not (self.root_cause and self.corrective_action):
			frappe.throw(_("Enter the root cause and corrective action before closing"))

	def on_submit(self):
		rows = [
			{
				"item_code": d.scrap_item, "qty": d.weight_kg, "t_warehouse": self.target_warehouse, "basic_rate": d.rate,
				"set_basic_rate_manually": 1, "expense_account": settings().scrap_recovery_account,
			}
			for d in self.items
		]
		self.db_set("stock_entry", make_stock_entry("Material Receipt", self.company, rows, self.posting_date, _("Production wastage {0}").format(self.name)))

	def on_cancel(self):
		cancel_linked("Stock Entry", self.stock_entry)
