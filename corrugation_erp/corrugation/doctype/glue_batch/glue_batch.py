import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from corrugation_erp.utils import cancel_linked, make_stock_entry, settings


class GlueBatch(Document):
	def before_insert(self):
		self.update({"stock_entry": None, "deviation_approved_by": None})

	def validate(self):
		formulation = frappe.get_doc("Glue Formulation", self.formulation)
		if formulation.docstatus != 1 or not formulation.is_active:
			frappe.throw(_("Formulation {0} is not approved and active").format(self.formulation))
		if flt(self.planned_qty) <= 0 or flt(self.actual_qty) <= 0:
			frappe.throw(_("Planned and actual batch quantity must be greater than zero"))
		planned = {d.item_code: flt(d.qty_per_100_kg) * flt(self.planned_qty) / 100 for d in formulation.ingredients}
		if not self.items:
			for item, qty in planned.items():
				self.append("items", {"item_code": item, "actual_qty": qty})
		for d in self.items:
			d.planned_qty = flt(planned.get(d.item_code), 3)
			d.uom = frappe.db.get_value("Item", d.item_code, "stock_uom")
		self.set_result(formulation, planned)

	def set_result(self, formulation, planned):
		deviations = [d.item_code for d in self.items if d.item_code not in planned]
		deviations += [item for item in planned if item not in {d.item_code for d in self.items}]
		for reading in ("viscosity", "gel_temp", "solids"):
			low, high = flt(formulation.get(f"{reading}_min")), flt(formulation.get(f"{reading}_max"))
			if (low and flt(self.get(reading)) < low) or (high and flt(self.get(reading)) > high):
				deviations.append(self.meta.get_label(reading))
		self.quality_result = "Deviation" if deviations else "Within Limits"
		self.flags.deviations = deviations

	def before_submit(self):
		if self.quality_result != "Deviation":
			return
		role = settings().fifo_approver_role or "Manufacturing Manager"
		if not self.deviation_reason or not {role, "Manufacturing Manager"} & set(frappe.get_roles()):
			frappe.throw(
				_("Outside the approved formulation: {0}. A Manufacturing Manager must enter the reason and submit.").format(", ".join(self.flags.deviations))
			)
		self.deviation_approved_by = frappe.session.user

	def on_submit(self):
		glue = frappe.db.get_value("Glue Formulation", self.formulation, "glue_item")
		rows = [
			{"item_code": d.item_code, "qty": d.actual_qty, "s_warehouse": self.source_warehouse}
			for d in self.items
			if flt(d.actual_qty) and frappe.db.get_value("Item", d.item_code, "is_stock_item")
		]
		rows.append({"item_code": glue, "qty": self.actual_qty, "t_warehouse": self.target_warehouse, "is_finished_item": 1})
		self.db_set("stock_entry", make_stock_entry("Repack", self.company, rows, self.posting_date, _("Glue batch {0}").format(self.name)))

	def on_cancel(self):
		cancel_linked("Stock Entry", self.stock_entry)
