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
		{"fieldname": "fifo_rank", "label": _("FIFO Order"), "fieldtype": "Int", "width": 80},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 200},
		{"fieldname": "batch_no", "label": _("Reel / Lot"), "fieldtype": "Link", "options": "Batch", "width": 140},
		{"fieldname": "warehouse", "label": _("Warehouse"), "fieldtype": "Link", "options": "Warehouse", "width": 150},
		{"fieldname": "location", "label": _("Rack / Bay"), "fieldtype": "Data", "width": 90},
		{"fieldname": "inward_date", "label": _("Inward Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "age", "label": _("Age (Days)"), "fieldtype": "Int", "width": 80},
		{"fieldname": "qty", "label": _("Balance Qty"), "fieldtype": "Float", "width": 100},
		{"fieldname": "rate", "label": _("Layer Rate"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "value", "label": _("Layer Value"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "supplier_reel_no", "label": _("Supplier Reel No"), "fieldtype": "Data", "width": 120},
		{"fieldname": "quality_status", "label": _("Quality"), "fieldtype": "Data", "width": 90},
		{"fieldname": "reserved", "label": _("Reserved for"), "fieldtype": "Link", "options": "Sales Order", "width": 140},
	]


def data(filters):
	conditions = "and i.item_code = %(item_code)s" if filters.item_code else ""
	conditions += " and b.warehouse = %(warehouse)s" if filters.warehouse else ""
	rows = frappe.db.sql(
		f"""select b.item_code, e.batch_no, b.warehouse, sum(e.qty) qty, sum(e.stock_value_difference) value,
			bt.corr_location location, coalesce(bt.corr_inward_date, bt.manufacturing_date, date(bt.creation)) inward_date,
			bt.corr_supplier_reel_no supplier_reel_no, bt.corr_quality_status quality_status, bt.corr_reserved_sales_order reserved
		from `tabSerial and Batch Entry` e
		join `tabSerial and Batch Bundle` b on b.name = e.parent
		join `tabBatch` bt on bt.name = e.batch_no
		join `tabItem` i on i.name = b.item_code
		where b.company = %(company)s and b.docstatus = 1 and b.is_cancelled = 0 {conditions}
		group by b.item_code, e.batch_no, b.warehouse having sum(e.qty) > 0.001
		order by b.item_code, b.warehouse, inward_date, bt.creation""",
		filters, as_dict=True,
	)
	key, rank = None, 0
	for r in rows:
		rank = rank + 1 if key == (r.item_code, r.warehouse) else 1
		key = (r.item_code, r.warehouse)
		r.fifo_rank = rank
		r.age = frappe.utils.date_diff(frappe.utils.nowdate(), r.inward_date)
		r.rate = flt(r.value) / r.qty
	return rows
