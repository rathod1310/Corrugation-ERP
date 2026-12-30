import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from corrugation_erp.utils import cancel_linked, make_stock_entry


class ScrapBale(Document):
	def before_insert(self):
		self.update({"stock_entry": None, "batch_no": None})

	def validate(self):
		self.net_weight = flt(flt(self.gross_weight) - flt(self.tare_weight), 3)
		if self.net_weight <= 0:
			frappe.throw(_("Net weight must be greater than zero"))
		contents = sum(flt(d.weight_kg) for d in self.items)
		if abs(contents - self.net_weight) > 0.01 * self.net_weight:
			frappe.throw(_("Contents {0} Kg do not match the net bale weight {1} Kg").format(contents, self.net_weight))

	def on_submit(self):
		batch = frappe.get_doc({
			"doctype": "Batch", "batch_id": self.name, "item": self.bale_item, "manufacturing_date": self.posting_date,
			"corr_inward_date": self.posting_date, "corr_location": self.storage_location,
		}).insert(ignore_permissions=True)
		rows = [{"item_code": d.scrap_item, "qty": d.weight_kg, "s_warehouse": self.source_warehouse} for d in self.items]
		rows.append({
			"item_code": self.bale_item, "qty": self.net_weight, "t_warehouse": self.target_warehouse, "is_finished_item": 1,
			"batch_no": batch.name, "use_serial_batch_fields": 1,
		})
		self.db_set({
			"batch_no": batch.name,
			"stock_entry": make_stock_entry("Repack", self.company, rows, self.posting_date, _("Scrap bale {0}").format(self.name)),
		})

	def on_cancel(self):
		cancel_linked("Stock Entry", self.stock_entry)
