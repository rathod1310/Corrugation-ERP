import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, time_diff_in_seconds

from corrugation_erp.utils import settings


class VehicleGateEntry(Document):
	def before_insert(self):
		self.exception_approved_by = None

	def validate(self):
		self.net_weight = abs(flt(self.gross_weight) - flt(self.tare_weight)) if self.gross_weight and self.tare_weight else 0
		self.set_turnaround()
		if self.purpose in ("Purchase Receipt", "Sales Dispatch", "Purchase Return", "Sales Return", "Scrap Sale") and not self.reference_name:
			frappe.throw(_("Select the document for {0}").format(_(self.purpose)))
		if self.purpose == "Returnable Gate Pass" and not self.expected_return:
			frappe.throw(_("Enter the expected return date"))
		if self.reference_name:
			company = frappe.db.get_value(self.reference_doctype, self.reference_name, "company") if frappe.get_meta(self.reference_doctype).has_field("company") else None
			if company and company != self.company:
				frappe.throw(_("{0} belongs to another company").format(self.reference_name))

	def before_submit(self):
		mismatch = flt(self.declared_qty) and flt(self.verified_qty) != flt(self.declared_qty)
		undispatched = self.direction == "Outward" and self.reference_name and self.reference_doctype in ("Delivery Note", "Delivery Trip", "Sales Invoice") and frappe.db.get_value(self.reference_doctype, self.reference_name, "docstatus") != 1
		if undispatched:
			frappe.throw(_("{0} is not submitted, the vehicle cannot leave").format(self.reference_name))
		if mismatch:
			role = settings().fifo_approver_role or "Stock Manager"
			if not self.exception_reason or role not in frappe.get_roles():
				frappe.throw(_("Verified quantity differs from the document. A {0} must enter the reason and submit.").format(role))
			self.exception_approved_by = frappe.session.user

	def on_update_after_submit(self):
		self.set_turnaround()
		self.db_set("turnaround_minutes", self.turnaround_minutes)

	def set_turnaround(self):
		if self.out_time:
			seconds = time_diff_in_seconds(self.out_time, self.in_time)
			if seconds < 0:
				frappe.throw(_("Gate Out cannot be before Gate In"))
			self.turnaround_minutes = flt(seconds / 60, 1)
