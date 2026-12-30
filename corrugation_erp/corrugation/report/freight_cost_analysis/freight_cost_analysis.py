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
		{"fieldname": "trip", "label": _("Trip"), "fieldtype": "Link", "options": "Delivery Trip", "width": 150},
		{"fieldname": "trip_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "delivery_note", "label": _("Delivery Note"), "fieldtype": "Link", "options": "Delivery Note", "width": 140},
		{"fieldname": "customer", "label": _("Customer"), "fieldtype": "Link", "options": "Customer", "width": 160},
		{"fieldname": "route", "label": _("Route"), "fieldtype": "Link", "options": "Transport Route", "width": 150},
		{"fieldname": "ownership", "label": _("Vehicle"), "fieldtype": "Data", "width": 80},
		{"fieldname": "transporter", "label": _("Transporter"), "fieldtype": "Link", "options": "Supplier", "width": 150},
		{"fieldname": "freight_term", "label": _("Freight Term"), "fieldtype": "Data", "width": 190},
		{"fieldname": "weight", "label": _("Weight (Kg)"), "fieldtype": "Float", "width": 100},
		{"fieldname": "freight", "label": _("Freight"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "per_ton", "label": _("Freight / Ton"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "percent_of_value", "label": _("% of Sales Value"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "recoverable", "label": _("Recoverable"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "recovered", "label": _("Recovered"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "pending", "label": _("Recovery Pending"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "pod_status", "label": _("POD"), "fieldtype": "Data", "width": 100},
	]


def data(filters):
	freight_item = frappe.get_cached_doc("Corrugation Settings").freight_item
	rows = frappe.db.sql(
		"""select t.name trip, date(t.departure_time) trip_date, s.delivery_note, s.customer, t.corr_route route, t.corr_ownership ownership,
			t.corr_transporter transporter, s.corr_freight_term freight_term, s.corr_weight_kg weight, s.corr_allocated_freight freight,
			s.corr_value value, s.corr_pod_status pod_status
		from `tabDelivery Trip` t join `tabDelivery Stop` s on s.parent = t.name
		where t.docstatus = 1 and t.company = %(company)s and date(t.departure_time) between %(from_date)s and %(to_date)s
		order by t.departure_time desc, s.idx""",
		filters, as_dict=True,
	)
	for r in rows:
		r.per_ton = 1000 * flt(r.freight) / r.weight if flt(r.weight) else 0
		r.percent_of_value = 100 * flt(r.freight) / r.value if flt(r.value) else 0
		r.recoverable = flt(r.freight) if r.freight_term in ("We Pay and Recover", "We Bear - Billed Separately") else 0
		r.recovered = 0
		if r.recoverable:
			r.recovered = min(r.recoverable, flt(frappe.db.sql(
				"""select sum(f.base_net_amount) from `tabSales Invoice` si join `tabSales Invoice Item` f on f.parent = si.name
				where si.docstatus = 1 and f.item_code = %s and si.name in (select parent from `tabSales Invoice Item` where delivery_note = %s and docstatus = 1)""",
				(freight_item, r.delivery_note))[0][0]))
		r.pending = r.recoverable - r.recovered
	return rows
