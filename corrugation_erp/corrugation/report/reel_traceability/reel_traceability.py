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
		{"fieldname": "reel", "label": _("Reel"), "fieldtype": "Link", "options": "Batch", "width": 140},
		{"fieldname": "item_code", "label": _("Paper"), "fieldtype": "Link", "options": "Item", "width": 190},
		{"fieldname": "supplier", "label": _("Supplier"), "fieldtype": "Link", "options": "Supplier", "width": 150},
		{"fieldname": "receipt", "label": _("Receipt"), "fieldtype": "Link", "options": "Purchase Receipt", "width": 130},
		{"fieldname": "work_order", "label": _("Work Order"), "fieldtype": "Link", "options": "Work Order", "width": 150},
		{"fieldname": "used_kg", "label": _("Used (Kg)"), "fieldtype": "Float", "width": 90},
		{"fieldname": "cost", "label": _("Cost Used"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "fg_batch", "label": _("Box Batch"), "fieldtype": "Link", "options": "Batch", "width": 130},
		{"fieldname": "delivery_note", "label": _("Delivery Note"), "fieldtype": "Link", "options": "Delivery Note", "width": 140},
		{"fieldname": "delivered_qty", "label": _("Boxes Delivered"), "fieldtype": "Float", "width": 120},
		{"fieldname": "customer", "label": _("Customer"), "fieldtype": "Link", "options": "Customer", "width": 160},
		{"fieldname": "sales_order", "label": _("Sales Order"), "fieldtype": "Link", "options": "Sales Order", "width": 150},
	]


def data(filters):
	if not (filters.batch_no or filters.work_order or filters.fg_batch):
		return []
	entries = """from `tabStock Entry` se join `tabStock Entry Detail` d on d.parent = se.name
		join `tabSerial and Batch Entry` e on e.parent = d.serial_and_batch_bundle
		where se.docstatus = 1 and se.purpose = 'Manufacture' and se.company = %(company)s"""
	conditions = ""
	if filters.batch_no:
		conditions += " and e.batch_no = %(batch_no)s"
	if filters.work_order:
		conditions += " and se.work_order = %(work_order)s"
	if filters.fg_batch:
		conditions += f" and se.name in (select se.name {entries} and d.is_finished_item = 1 and e.batch_no = %(fg_batch)s)"
	used = frappe.db.sql(
		f"""select e.batch_no reel, d.item_code, se.name entry, se.work_order, sum(abs(e.qty)) used_kg, sum(abs(e.stock_value_difference)) cost
		{entries} and ifnull(d.s_warehouse, '') != '' {conditions} group by e.batch_no, d.item_code, se.name, se.work_order order by e.batch_no""",
		filters, as_dict=True,
	)
	out = []
	for u in used:
		batch = frappe.db.get_value("Batch", u.reel, ["supplier", "reference_doctype", "reference_name"], as_dict=True)
		u.supplier = batch.supplier
		u.receipt = batch.reference_name if batch.reference_doctype == "Purchase Receipt" else None
		u.sales_order = frappe.db.get_value("Work Order", u.work_order, "sales_order")
		boxes = frappe.db.sql(
			"""select distinct e.batch_no from `tabStock Entry Detail` d join `tabSerial and Batch Entry` e on e.parent = d.serial_and_batch_bundle
			where d.parent = %s and d.is_finished_item = 1""", u.entry, pluck=True)
		first = True
		for fg in boxes or [None]:
			deliveries = frappe.db.sql(
				"""select dn.name delivery_note, dn.customer, sum(abs(e.qty)) delivered_qty from `tabDelivery Note` dn join `tabDelivery Note Item` d on d.parent = dn.name
				join `tabSerial and Batch Entry` e on e.parent = d.serial_and_batch_bundle
				where dn.docstatus = 1 and dn.is_return = 0 and e.batch_no = %s group by dn.name, dn.customer""", fg, as_dict=True)
			for dn in deliveries or [frappe._dict()]:
				row = frappe._dict(u, fg_batch=fg, **dn)
				if not first:  # the paper is counted once
					row.used_kg = row.cost = 0
				first = False
				out.append(row)
	return out
