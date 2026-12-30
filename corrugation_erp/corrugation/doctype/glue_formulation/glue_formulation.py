import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class GlueFormulation(Document):
	def validate(self):
		total = sum(flt(d.qty_per_100_kg) for d in self.ingredients)
		if abs(total - 100) > 0.01:
			frappe.throw(_("Ingredients must add up to 100 Kg, they add up to {0}").format(flt(total, 3)))

	def on_submit(self):
		# one active version per formulation name
		for name in frappe.get_all(
			"Glue Formulation", {"formulation_name": self.formulation_name, "docstatus": 1, "name": ["!=", self.name]}, pluck="name"
		):
			frappe.db.set_value("Glue Formulation", name, "is_active", 0)
