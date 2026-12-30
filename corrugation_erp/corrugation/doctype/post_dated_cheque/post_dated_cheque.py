import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, nowdate

from corrugation_erp.utils import cancel_linked


class PostDatedCheque(Document):
	def before_insert(self):
		# an amended cheque starts again
		self.update({"status": "Pending", "deposit_date": None, "payment_entry": None, "bounce_reason": None})

	def validate(self):
		if flt(self.amount) <= 0:
			frappe.throw(_("Amount must be greater than zero"))
		if (self.direction == "Received") != (self.party_type == "Customer"):
			frappe.throw(_("Cheques are received from customers and issued to suppliers"))
		if self.reference_name:
			party = frappe.db.get_value(self.reference_doctype, self.reference_name, self.party_type.lower())
			if party != self.party:
				frappe.throw(_("{0} belongs to another party").format(self.reference_name))

	def on_cancel(self):
		cancel_linked("Payment Entry", self.payment_entry)
		self.db_set("status", "Cancelled")

	def _check(self, *allowed):
		self.check_permission("submit")
		if self.docstatus != 1 or self.status not in allowed:
			frappe.throw(_("Not allowed while the cheque is {0}").format(_(self.status)))

	@frappe.whitelist()
	def deposit(self, date=None):
		self._check("Pending", "Bounced")
		date = getdate(date or nowdate())
		if date < getdate(self.cheque_date):
			frappe.throw(_("The cheque is dated {0} and cannot be presented earlier").format(frappe.format(self.cheque_date, "Date")))
		self.db_set({"status": "Deposited", "deposit_date": date})

	@frappe.whitelist()
	def realise(self, date=None):
		"""The bank cleared the cheque: only now is the party balance settled."""
		self._check("Deposited")
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		date = getdate(date or nowdate())
		if self.reference_name:
			pe = get_payment_entry(self.reference_doctype, self.reference_name, party_amount=self.amount, bank_account=self.bank_account)
		else:
			from erpnext.accounts.party import get_party_account

			received = self.direction == "Received"
			party_account = get_party_account(self.party_type, self.party, self.company)
			pe = frappe.new_doc("Payment Entry")
			pe.update({
				"payment_type": "Receive" if received else "Pay", "company": self.company, "party_type": self.party_type, "party": self.party,
				"paid_from": party_account if received else self.bank_account, "paid_to": self.bank_account if received else party_account,
				"paid_amount": self.amount, "received_amount": self.amount, "source_exchange_rate": 1, "target_exchange_rate": 1,
			})
		pe.update({"posting_date": date, "reference_no": self.cheque_no, "reference_date": self.cheque_date, "remarks": _("Cheque {0} on {1}, {2}").format(self.cheque_no, self.drawn_on, self.name)})
		if frappe.db.exists("Mode of Payment", "Cheque"):
			pe.mode_of_payment = "Cheque"
		pe.insert()
		pe.submit()
		self.db_set({"status": "Realised", "payment_entry": pe.name})
		return pe.name

	@frappe.whitelist()
	def bounce(self, reason):
		self._check("Deposited")
		self.db_set({"status": "Bounced", "bounce_reason": reason})
