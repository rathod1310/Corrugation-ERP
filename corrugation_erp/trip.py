"""Transport on the standard Delivery Trip: own and hired vehicles, rate cards, freight allocation and proof of delivery."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from corrugation_erp.utils import applies, settings


def validate(doc, method=None):
	if not applies(doc):
		return
	set_vehicle(doc)
	set_loads(doc)
	set_freight(doc)
	allocate(doc)


def set_vehicle(doc):
	v = frappe.db.get_value("Vehicle", doc.vehicle, ["corr_ownership", "corr_transporter", "corr_vehicle_type", "corr_capacity_kg"], as_dict=True)
	doc.corr_ownership = v.corr_ownership or "Own"
	doc.corr_vehicle_type = v.corr_vehicle_type
	doc.corr_capacity_kg = v.corr_capacity_kg
	if doc.corr_ownership == "Hired":
		doc.corr_transporter = doc.corr_transporter or v.corr_transporter
		if not doc.corr_transporter:
			frappe.throw(_("Select the transporter of the hired vehicle"))
	else:
		doc.corr_transporter = None


def set_loads(doc):
	doc.corr_total_weight = 0
	for stop in doc.delivery_stops:
		if stop.delivery_note:
			dn = frappe.db.get_value("Delivery Note", stop.delivery_note, ["total_net_weight", "base_net_total", "total_qty", "corr_freight_term", "company"], as_dict=True)
			if dn.company != doc.company:
				frappe.throw(_("{0} belongs to another company").format(stop.delivery_note))
			stop.update({"corr_weight_kg": dn.total_net_weight, "corr_value": dn.base_net_total, "corr_qty": dn.total_qty, "corr_freight_term": dn.corr_freight_term})
		doc.corr_total_weight += flt(stop.corr_weight_kg)


def set_freight(doc):
	if doc.corr_ownership == "Own":
		doc.corr_freight_amount = 0
		doc.corr_distance_km = max(0, flt(doc.corr_end_odometer) - flt(doc.corr_start_odometer)) if doc.corr_end_odometer else 0
		doc.corr_mileage = flt(doc.corr_distance_km / doc.corr_fuel_litres, 2) if flt(doc.corr_fuel_litres) else 0
		doc.corr_total_cost = sum(flt(doc.get(f)) for f in ("corr_fuel_cost", "corr_toll", "corr_driver_expense", "corr_other_expense"))
		return
	card = find_rate(doc.corr_transporter, doc.corr_route, doc.corr_vehicle_type, doc.departure_time)
	distance = flt(frappe.db.get_value("Transport Route", doc.corr_route, "distance_km")) if doc.corr_route else 0
	doc.corr_distance_km = distance
	contracted = 0
	if card:
		doc.corr_rate_card = card.name
		factor = {"Per Trip": 1, "Per Ton": flt(doc.corr_total_weight) / 1000, "Per Km": distance}[card.basis]
		contracted = flt(card.rate * factor, 2)
	doc.corr_contracted_freight = contracted
	if not flt(doc.corr_freight_amount):
		doc.corr_freight_amount = contracted
	doc.corr_total_cost = flt(doc.corr_freight_amount) + flt(doc.corr_detention)


def find_rate(transporter, route, vehicle_type, date):
	date = getdate(date)
	for card in frappe.get_all(
		"Freight Rate Card", {"transporter": transporter, "route": route, "vehicle_type": vehicle_type, "valid_from": ["<=", date]},
		["name", "basis", "rate", "valid_upto"], order_by="valid_from desc",
	):
		if not card.valid_upto or getdate(card.valid_upto) >= date:
			return card


def allocate(doc):
	"""Share the trip cost over the consignments; the last one takes the rounding."""
	field = {"Weight": "corr_weight_kg", "Value": "corr_value", "Quantity": "corr_qty"}[settings().freight_allocation_basis or "Weight"]
	total = sum(flt(s.get(field)) for s in doc.delivery_stops)
	left = flt(doc.corr_total_cost)
	for i, stop in enumerate(doc.delivery_stops):
		last = i == len(doc.delivery_stops) - 1
		share = left if last else flt(flt(doc.corr_total_cost) * (flt(stop.get(field)) / total if total else 1 / len(doc.delivery_stops)), 2)
		stop.corr_allocated_freight = flt(share, 2)
		left -= share


def before_submit(doc, method=None):
	if not applies(doc):
		return
	doc.corr_rate_approved_by = None
	for stop in doc.delivery_stops:
		if stop.delivery_note and not stop.corr_freight_term:
			frappe.throw(_("Row {0}: {1} has no Freight Term").format(stop.idx, stop.delivery_note))
	if flt(doc.corr_capacity_kg) and flt(doc.corr_total_weight) > flt(doc.corr_capacity_kg):
		frappe.throw(_("Load {0} Kg is above the vehicle capacity {1} Kg").format(doc.corr_total_weight, doc.corr_capacity_kg))
	expired = [
		label for field, label in (("corr_insurance_upto", _("Insurance")), ("corr_fitness_upto", _("Fitness")), ("corr_permit_upto", _("Permit")), ("corr_puc_upto", _("Pollution certificate")), ("corr_rc_upto", _("RC")))
		if (d := frappe.db.get_value("Vehicle", doc.vehicle, field)) and getdate(d) < getdate(doc.departure_time)
	]
	if expired:
		frappe.throw(_("Vehicle documents expired: {0}").format(", ".join(expired)))
	if doc.corr_ownership == "Hired" and abs(flt(doc.corr_freight_amount) - flt(doc.corr_contracted_freight)) > 0.5:
		role = settings().fifo_approver_role or "Stock Manager"
		if not doc.corr_rate_override_reason or role not in frappe.get_roles():
			frappe.throw(_("Freight differs from the rate card ({0}). A {1} must enter the reason and submit.").format(doc.corr_contracted_freight, role))
		doc.corr_rate_approved_by = frappe.session.user


def on_change(doc, method=None):
	"""Post each consignment's freight share to its delivery note."""
	if not applies(doc) or doc.docstatus != 1:
		return
	for stop in doc.delivery_stops:
		if stop.delivery_note:
			frappe.db.set_value("Delivery Note", stop.delivery_note, {
				"corr_allocated_freight": stop.corr_allocated_freight, "corr_pod_status": stop.corr_pod_status, "corr_delivered_on": stop.corr_delivered_on,
			})


def before_update_after_submit(doc, method=None):
	if not applies(doc):
		return
	billed = frappe.db.get_value("Purchase Invoice", {"corr_delivery_trip": doc.name, "docstatus": 1})
	before = doc.get_doc_before_save()
	if billed and before and flt(before.corr_detention) != flt(doc.corr_detention):
		frappe.throw(_("The trip is already billed in {0}").format(billed))
	for stop in doc.delivery_stops:
		if stop.corr_pod_status in ("Delivered", "Delivered with Exception"):
			if not stop.corr_received_by or not stop.corr_delivered_on:
				frappe.throw(_("Row {0}: enter who received the goods and when").format(stop.idx))
			stop.visited = 1
	set_freight(doc)
	allocate(doc)


def on_cancel(doc, method=None):
	if not applies(doc):
		return
	for stop in doc.delivery_stops:
		if stop.delivery_note:
			frappe.db.set_value("Delivery Note", stop.delivery_note, {"corr_allocated_freight": 0, "corr_pod_status": None, "corr_delivered_on": None})


def billable_freight(trip):
	return flt(trip.corr_freight_amount) + flt(trip.corr_detention)


def check_billable(trip):
	if trip.docstatus != 1 or trip.corr_ownership != "Hired":
		frappe.throw(_("Only submitted trips on hired vehicles are billed by a transporter"))
	if not trip.corr_lr_no:
		frappe.throw(_("Enter the lorry receipt number on the trip first"))
	pending = [str(s.idx) for s in trip.delivery_stops if s.corr_pod_status not in ("Delivered", "Delivered with Exception")]
	if pending:
		frappe.throw(_("Proof of delivery is missing for stop {0}").format(", ".join(pending)))


@frappe.whitelist()
def make_transporter_bill(source_name):
	frappe.has_permission("Purchase Invoice", "create", throw=True)
	trip = frappe.get_doc("Delivery Trip", source_name)
	trip.check_permission("read")
	check_billable(trip)
	pi = frappe.new_doc("Purchase Invoice")
	pi.update({"supplier": trip.corr_transporter, "company": trip.company, "corr_delivery_trip": trip.name, "bill_no": trip.corr_lr_no, "bill_date": getdate(trip.departure_time)})
	pi.append("items", {"item_code": settings().freight_item, "qty": 1, "rate": billable_freight(trip), "description": _("Freight for trip {0}, LR {1}").format(trip.name, trip.corr_lr_no)})
	pi.run_method("set_missing_values")
	pi.items[0].rate = billable_freight(trip)
	pi.run_method("calculate_taxes_and_totals")
	return pi


@frappe.whitelist()
def add_freight_recovery(sales_invoice):
	"""Customer bears the freight we paid: add it to the draft invoice (once)."""
	si = frappe.get_doc("Sales Invoice", sales_invoice)
	si.check_permission("write")
	if si.docstatus != 0 or si.corr_freight_term not in ("We Pay and Recover", "We Bear - Billed Separately"):
		frappe.throw(_("Freight is recovered on draft invoices whose freight term makes the customer pay it"))
	item = settings().freight_item
	if any(r.item_code == item for r in si.items):
		frappe.throw(_("Freight is already on this invoice"))
	notes = {r.delivery_note for r in si.items if r.delivery_note}
	amount = sum(flt(frappe.db.get_value("Delivery Note", n, "corr_allocated_freight")) for n in notes)
	if amount <= 0:
		frappe.throw(_("No freight has been posted to the delivery notes yet"))
	si.append("items", {"item_code": item, "qty": 1, "rate": amount, "description": _("Freight recovered at actuals")})
	si.save()
	return amount
