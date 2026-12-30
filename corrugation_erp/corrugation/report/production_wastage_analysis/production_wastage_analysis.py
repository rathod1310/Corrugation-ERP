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
		{"fieldname": "grouping", "label": _("Group"), "fieldtype": "Data", "width": 240},
		{"fieldname": "kg", "label": _("Waste (Kg)"), "fieldtype": "Float", "width": 110},
		{"fieldname": "share", "label": _("Share %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "cumulative", "label": _("Cumulative %"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "value", "label": _("Recovery Value"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "entries", "label": _("Entries"), "fieldtype": "Int", "width": 80},
		{"fieldname": "above_target", "label": _("Above Target"), "fieldtype": "Int", "width": 110},
		{"fieldname": "open_actions", "label": _("Open Actions"), "fieldtype": "Int", "width": 110},
	]


GROUPS = {
	"Stage": "w.operation", "Machine": "w.workstation", "Reason": "d.reason", "Scrap Type": "d.scrap_item", "Shift": "w.shift",
	"Product": "wo.production_item", "Order": "wo.sales_order", "Month": "date_format(w.posting_date, '%%Y-%%m')",
}


def data(filters):
	group = GROUPS.get(filters.group_by, GROUPS["Reason"])
	rows = frappe.db.sql(
		f"""select ifnull({group}, 'Not set') grouping, sum(d.weight_kg) kg, sum(d.amount) value, count(distinct w.name) entries,
			count(distinct if(w.above_target = 1, w.name, null)) above_target, count(distinct if(w.closure_status = 'Open', w.name, null)) open_actions
		from `tabProduction Wastage` w join `tabProduction Wastage Item` d on d.parent = w.name left join `tabWork Order` wo on wo.name = w.work_order
		where w.docstatus = 1 and w.company = %(company)s and w.posting_date between %(from_date)s and %(to_date)s
		group by {group} order by kg desc""",
		filters, as_dict=True,
	)
	total, running = sum(flt(r.kg) for r in rows), 0
	for r in rows:
		running += flt(r.kg)
		r.share, r.cumulative = 100 * flt(r.kg) / total, 100 * running / total
	return rows
