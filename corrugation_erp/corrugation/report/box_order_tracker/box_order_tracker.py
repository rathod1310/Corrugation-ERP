import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.setdefault("company", frappe.get_cached_doc("Corrugation Settings").company)
	filters.setdefault("from_date", "2000-01-01")
	filters.setdefault("to_date", "2099-12-31")
	return columns(filters), data(filters)


def columns(filters):
	return [
		{"fieldname": "sales_order", "label": _("Sales Order"), "fieldtype": "Link", "options": "Sales Order", "width": 160},
		{"fieldname": "customer", "label": _("Customer"), "fieldtype": "Link", "options": "Customer", "width": 160},
		{"fieldname": "item_code", "label": _("Box"), "fieldtype": "Link", "options": "Item", "width": 120},
		{"fieldname": "stage", "label": _("Current Stage"), "fieldtype": "Data", "width": 170},
		{"fieldname": "delivery_date", "label": _("Due Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "delay", "label": _("Days Late"), "fieldtype": "Int", "width": 80},
		{"fieldname": "qty", "label": _("Ordered"), "fieldtype": "Float", "width": 90},
		{"fieldname": "planned", "label": _("In Work Orders"), "fieldtype": "Float", "width": 110},
		{"fieldname": "operations", "label": _("Operations Done"), "fieldtype": "Data", "width": 120},
		{"fieldname": "produced", "label": _("Produced"), "fieldtype": "Float", "width": 90},
		{"fieldname": "delivered", "label": _("Dispatched"), "fieldtype": "Float", "width": 90},
		{"fieldname": "balance", "label": _("To Dispatch"), "fieldtype": "Float", "width": 100},
		{"fieldname": "billed_percent", "label": _("Invoiced %"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "quotation", "label": _("Quotation"), "fieldtype": "Link", "options": "Quotation", "width": 150},
	]


def data(filters):
	conditions = "and so.customer = %(customer)s" if filters.customer else ""
	rows = frappe.db.sql(
		f"""select so.name sales_order, so.customer, d.item_code, d.delivery_date, d.stock_qty qty, d.delivered_qty * d.conversion_factor delivered,
			100 * d.billed_amt / nullif(d.amount, 0) billed_percent, d.prevdoc_docname quotation
		from `tabSales Order` so join `tabSales Order Item` d on d.parent = so.name
		where so.docstatus = 1 and so.company = %(company)s and so.transaction_date between %(from_date)s and %(to_date)s {conditions}
		order by d.delivery_date""",
		filters, as_dict=True,
	)
	for r in rows:
		wo = frappe.db.sql(
			"""select sum(qty) planned, sum(produced_qty) produced from `tabWork Order`
			where docstatus = 1 and sales_order = %s and production_item = %s""", (r.sales_order, r.item_code), as_dict=True)[0]
		ops = frappe.db.sql(
			"""select count(*), sum(jc.docstatus = 1) from `tabJob Card` jc join `tabWork Order` wo on wo.name = jc.work_order
			where jc.docstatus < 2 and wo.docstatus = 1 and wo.sales_order = %s and wo.production_item = %s""", (r.sales_order, r.item_code))[0]
		r.planned, r.produced, r.balance = flt(wo.planned), flt(wo.produced), flt(r.qty) - flt(r.delivered)
		r.operations = f"{int(ops[1] or 0)} / {ops[0]}" if ops[0] else ""
		late_until = frappe.utils.nowdate() if r.balance > 0 else r.delivery_date
		r.delay = max(0, frappe.utils.date_diff(late_until, r.delivery_date))
		if r.balance <= 0:
			r.stage = _("Closed") if flt(r.billed_percent) >= 99.9 else _("Dispatched, to invoice")
		elif flt(r.delivered):
			r.stage = _("Partly dispatched")
		elif r.produced >= flt(r.qty):
			r.stage = _("Ready to dispatch")
		elif r.produced or ops[1]:
			r.stage = _("In production")
		elif r.planned:
			r.stage = _("Planned")
		else:
			r.stage = _("To plan")
	return rows
