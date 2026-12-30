import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class PlateandDie(Document):
	def validate(self):
		self.used_impressions = sum(cint(d.impressions) for d in self.usage_log)
		if self.status == "Active" and cint(self.life_impressions) and self.used_impressions >= self.life_impressions:
			frappe.msgprint(_("{0} has reached its rated life").format(self.tool_id), indicator="orange", alert=True)
		elif self.status == "Active" and cint(self.next_maintenance_at) and self.used_impressions >= self.next_maintenance_at:
			frappe.msgprint(_("Maintenance is due on {0}").format(self.tool_id), indicator="orange", alert=True)
