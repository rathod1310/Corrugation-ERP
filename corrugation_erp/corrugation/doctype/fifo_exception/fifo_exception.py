import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from corrugation_erp.utils import settings


class FIFOException(Document):
	def before_insert(self):
		self.update({"status": "Pending", "approved_by": None, "approved_on": None})

	def validate(self):
		before = self.get_doc_before_save()
		if not before or self.flags.decision:
			return
		if before.status != "Pending" or any(
			before.get(f) != self.get(f) for f in ("status", "voucher_type", "voucher_no", "item_code", "warehouse", "selected_batch")
		):
			frappe.throw(_("Use the Approve or Reject button. The request itself cannot be changed."))

	@frappe.whitelist()
	def decide(self, status, reason_code=None, remarks=None):
		role = settings().fifo_approver_role or "Stock Manager"
		if role not in frappe.get_roles():
			frappe.throw(_("Only {0} can decide FIFO exceptions").format(role), frappe.PermissionError)
		if self.status != "Pending":
			frappe.throw(_("Already {0}").format(_(self.status)))
		if status not in ("Approved", "Rejected"):
			frappe.throw(_("Invalid decision"))
		self.reason_code = reason_code or self.reason_code
		self.remarks = remarks or self.remarks
		if status == "Approved" and not self.reason_code:
			frappe.throw(_("Select a reason code"))
		self.update({"status": status, "approved_by": frappe.session.user, "approved_on": now_datetime()})
		self.flags.decision = True
		self.save()
