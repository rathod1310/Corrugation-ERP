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
		{"fieldname": "work_order", "label": _("Work Order"), "fieldtype": "Link", "options": "Work Order", "width": 160},
		{"fieldname": "sales_order", "label": _("Sales Order"), "fieldtype": "Link", "options": "Sales Order", "width": 150},
		{"fieldname": "production_item", "label": _("Box"), "fieldtype": "Link", "options": "Item", "width": 120},
		{"fieldname": "issued", "label": _("Paper Issued (Kg)"), "fieldtype": "Float", "width": 120},
		{"fieldname": "returned", "label": _("Returned (Kg)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "consumed", "label": _("Consumed (Kg)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "in_wip", "label": _("Still in WIP (Kg)"), "fieldtype": "Float", "width": 120},
		{"fieldname": "standard", "label": _("Standard (Kg)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "variance", "label": _("Over Standard (Kg)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "good_output", "label": _("Paper in Good Boxes (Kg)"), "fieldtype": "Float", "width": 160},
		{"fieldname": "scrap", "label": _("Scrap Weighed (Kg)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "unaccounted", "label": _("Unaccounted (Kg)"), "fieldtype": "Float", "width": 130},
		{"fieldname": "yield_percent", "label": _("Yield %"), "fieldtype": "Percent", "width": 90},
	]


def data(filters):
	rows = frappe.db.sql(
		"""select wo.name work_order, wo.sales_order, wo.production_item, wo.produced_qty, wo.bom_no, i.weight_per_unit
		from `tabWork Order` wo join `tabItem` i on i.name = wo.production_item
		where wo.docstatus = 1 and wo.company = %(company)s and date(wo.planned_start_date) between %(from_date)s and %(to_date)s
		order by wo.planned_start_date desc""",
		filters, as_dict=True,
	)
	for r in rows:
		moves = frappe.db.sql(
			"""select sum(case when se.purpose = 'Material Transfer for Manufacture' and se.is_return = 0 then d.transfer_qty else 0 end) issued,
				sum(case when se.is_return = 1 then d.transfer_qty else 0 end) returned,
				sum(case when se.purpose = 'Manufacture' then d.transfer_qty else 0 end) consumed
			from `tabStock Entry` se join `tabStock Entry Detail` d on d.parent = se.name join `tabItem` i on i.name = d.item_code
			where se.docstatus = 1 and se.work_order = %s and i.corr_gsm > 0 and d.s_warehouse is not null""",
			r.work_order, as_dict=True,
		)[0]
		r.update({k: flt(v) for k, v in moves.items()})
		r.in_wip = r.issued - r.returned - r.consumed
		r.standard = flt(frappe.db.sql(
			"select sum(b.stock_qty) from `tabBOM Item` b join `tabItem` i on i.name = b.item_code where b.parent = %s and i.corr_gsm > 0", r.bom_no)[0][0]) * r.produced_qty
		r.variance = r.consumed - r.standard if r.consumed else 0
		r.good_output = flt(r.weight_per_unit) * r.produced_qty
		r.scrap = flt(frappe.db.sql("select sum(total_kg) from `tabProduction Wastage` where docstatus = 1 and work_order = %s", r.work_order)[0][0])
		r.unaccounted = r.consumed - r.good_output - r.scrap if r.consumed else 0
		r.yield_percent = 100 * r.good_output / r.consumed if r.consumed else 0
	return rows
