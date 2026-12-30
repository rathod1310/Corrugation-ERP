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
		{"fieldname": "order_qty", "label": _("Order Qty"), "fieldtype": "Float", "width": 90},
		{"fieldname": "produced_qty", "label": _("Produced"), "fieldtype": "Float", "width": 90},
		{"fieldname": "rate", "label": _("Selling Rate"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "quoted_cost", "label": _("Quoted Cost / Box"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "material", "label": _("Actual Material / Box"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "conversion", "label": _("Actual Conversion / Box"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "scrap", "label": _("Scrap Recovery / Box"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "freight", "label": _("Freight / Box (ours)"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "actual_cost", "label": _("Actual Cost / Box"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "quoted_margin", "label": _("Quoted Margin %"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "actual_margin", "label": _("Actual Margin %"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "actual_profit", "label": _("Profit on Produced"), "fieldtype": "Currency", "width": 130},
	]


def data(filters):
	conditions = "and so.customer = %(customer)s" if filters.customer else ""
	rows = frappe.db.sql(
		f"""select so.name sales_order, so.customer, d.item_code, d.stock_qty order_qty, d.base_net_rate rate, spec.total_cost quoted_cost
		from `tabSales Order` so join `tabSales Order Item` d on d.parent = so.name
		join `tabItem` i on i.name = d.item_code
		left join `tabBox Specification` spec on spec.name = coalesce(d.corr_box_specification, i.corr_box_specification)
		where so.docstatus = 1 and so.company = %(company)s and so.transaction_date between %(from_date)s and %(to_date)s {conditions}
		order by so.transaction_date desc""",
		filters, as_dict=True,
	)
	for r in rows:
		key = {"so": r.sales_order, "item": r.item_code}
		# cost of the FIFO layers really consumed, as booked by the Manufacture entries
		made = frappe.db.sql(
			"""select sum(case when d.s_warehouse is not null and d.s_warehouse != '' then d.basic_amount else 0 end) material,
				sum(case when d.is_finished_item = 1 then d.additional_cost else 0 end) conversion,
				sum(case when d.is_finished_item = 1 then d.transfer_qty else 0 end) qty
			from `tabStock Entry` se join `tabStock Entry Detail` d on d.parent = se.name join `tabWork Order` wo on wo.name = se.work_order
			where se.docstatus = 1 and se.purpose = 'Manufacture' and wo.sales_order = %(so)s and wo.production_item = %(item)s""",
			key, as_dict=True,
		)[0]
		scrap = frappe.db.sql(
			"""select sum(w.total_value) from `tabProduction Wastage` w join `tabWork Order` wo on wo.name = w.work_order
			where w.docstatus = 1 and wo.sales_order = %(so)s and wo.production_item = %(item)s""", key)[0][0]
		# freight the customer pays is not our cost
		freight = frappe.db.sql(
			"""select sum(x.freight) / nullif(sum(x.qty), 0) from (select dn.corr_allocated_freight freight, sum(d.stock_qty) qty
				from `tabDelivery Note` dn join `tabDelivery Note Item` d on d.parent = dn.name
				where dn.docstatus = 1 and dn.is_return = 0 and d.against_sales_order = %(so)s and d.item_code = %(item)s
					and dn.corr_freight_term = 'We Bear - Included in Price' group by dn.name) x""", key)[0][0]
		r.produced_qty = flt(made.qty)
		r.quoted_margin = 100 * (flt(r.rate) - flt(r.quoted_cost)) / r.rate if r.rate else 0
		if not r.produced_qty:
			continue
		r.material = flt(made.material) / r.produced_qty
		r.conversion = flt(made.conversion) / r.produced_qty
		r.scrap = flt(scrap) / r.produced_qty
		r.freight = flt(freight)
		r.actual_cost = r.material + r.conversion - r.scrap + r.freight
		r.actual_margin = 100 * (flt(r.rate) - r.actual_cost) / r.rate if r.rate else 0
		r.actual_profit = (flt(r.rate) - r.actual_cost) * r.produced_qty
	return rows
