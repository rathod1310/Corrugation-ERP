import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate


class FreightRateCard(Document):
	def validate(self):
		if flt(self.rate) <= 0:
			frappe.throw(_("Rate must be greater than zero"))
		if self.valid_upto and getdate(self.valid_upto) < getdate(self.valid_from):
			frappe.throw(_("Valid Upto cannot be before Valid From"))
