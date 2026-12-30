"""The "Next" button on every document of the box flow.

`get` says what comes after a document, `create` makes it. A new document is always left as a draft for the user to check
and submit; when something only the user knows is missing (supplier, vehicle, cheque number) the filled form opens unsaved."""

import math

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, now_datetime, nowdate

from corrugation_erp.utils import applies, settings, stock_batches

REEL_ROUND = 100  # Kg; reels are bought whole
# these always need something only the user knows, so the filled form opens unsaved
ASK = {
	"purchase": "Select the supplier and check the rates.", "bill": "Enter the supplier's bill number and date.", "payment": "Enter the bank reference number and date.",
	"cheque": "Enter the cheque number, bank and cheque date.", "trip": "Select the vehicle, driver and route.", "wastage": "Enter the scrap type, weight and reason.",
	"bale": "Select the bale item and store, and enter the weight.", "scrap_sale": "Select the scrap buyer and enter the rate.",
}
DELIVERY_DAYS = 10  # first proposal on a new Sales Order, the user corrects it


# ---- what the form calls ----
@frappe.whitelist(methods=["GET"])
def get(doctype, name):
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")
	return [{k: s.get(k) for k in ("key", "label", "doctype", "state", "name")} for s in steps(doc) if s.state != "create" or frappe.has_permission(s.doctype, "create")]


@frappe.whitelist(methods=["POST"])
def create(doctype, name, key):
	# the row lock makes a double click wait, then find the draft already made
	doc = frappe.get_doc(doctype, name, for_update=True)
	doc.check_permission("read")
	step = next((s for s in steps(doc) if s.key == key), None)
	if not step:
		frappe.throw(_("This step is not available now. Reload the page."))
	if step.state != "create":
		return {"doctype": step.doctype, "name": step.name}
	frappe.has_permission(step.doctype, "create", throw=True)
	new = step.make()
	if isinstance(new, str):
		return {"doctype": step.doctype, "name": new}
	unsaved = frappe.parse_json(frappe.as_json(new.as_dict()))
	for d in (unsaved, *(row for rows in unsaved.values() if isinstance(rows, list) for row in rows)):
		d.update({"name": None, "__islocal": 1, "__unsaved": 1})
	if key in ASK:
		return {"doctype": step.doctype, "doc": unsaved, "reason": _(ASK[key])}
	frappe.db.savepoint("next_step")
	try:
		new.insert()
	except frappe.PermissionError:
		raise
	except frappe.ValidationError as e:
		frappe.db.rollback(save_point="next_step")
		frappe.clear_messages()
		return {"doctype": step.doctype, "doc": unsaved, "reason": frappe.utils.strip_html(str(e))}
	return {"doctype": step.doctype, "name": new.name, "created": 1}


def steps(doc):
	if doc.doctype not in FLOW or (doc.meta.has_field("company") and doc.get("company") and not applies(doc)):
		return []
	if doc.docstatus == 2 or (doc.docstatus == 0 and doc.meta.is_submittable and doc.doctype not in ("Purchase Receipt", "Stock Entry")):
		return []
	return [s for s in FLOW[doc.doctype](doc) if s]


# ---- helpers ----
def step(key, label, doctype, found, remaining, make):
	"""found: (name, docstatus), newest first. A draft is finished before another one is made."""
	draft = next((n for n, status in found if status == 0), None)
	if draft:
		return frappe._dict(key=key, label=label, doctype=doctype, state="draft", name=draft)
	if remaining:
		return frappe._dict(key=key, label=label, doctype=doctype, state="create", make=make)
	if found:
		return frappe._dict(key=key, label=label, doctype=doctype, state="done", name=found[0][0])


def docs(doctype, filters):
	return [(r.name, r.docstatus) for r in frappe.get_all(doctype, {"docstatus": ["<", 2], **filters}, ["name", "docstatus"], order_by="creation desc")]


def parents(child, doctype, filters):
	names = frappe.get_all(child, {"docstatus": ["<", 2], "parenttype": doctype, **filters}, pluck="parent", distinct=True)
	return docs(doctype, {"name": ["in", names]}) if names else []


def submitted(found):
	return any(status == 1 for _n, status in found)


def default_warehouse(item):
	return frappe.db.get_value("Item Default", {"parent": item, "company": settings().company}, "default_warehouse")


def in_stock(item, warehouse):
	return flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": warehouse}, "actual_qty")) if warehouse else 0


def usable_batches(item, warehouse, order):
	return [b for b in stock_batches(item, warehouse) if b.corr_quality_status not in ("Hold", "Rejected") and b.corr_reserved_sales_order in (None, "", order)]


def pick_oldest(doc, warehouse_field, order=None, only_available=False):
	"""One row per reel / lot, oldest first, as the FIFO rule wants."""
	rows, doc.items, taken = doc.items, [], {}
	for r in rows:
		warehouse = r.get(warehouse_field)
		if not warehouse or not frappe.get_cached_value("Item", r.item_code, "has_batch_no"):
			doc.append("items", r)
			continue
		base = {k: v for k, v in r.as_dict().items() if k not in ("name", "idx", "batch_no", "serial_and_batch_bundle")}
		factor = flt(r.conversion_factor) or 1
		need = flt(r.qty) * factor
		for b in usable_batches(r.item_code, warehouse, order):
			take = flt(min(need, b.qty - taken.get(b.batch_no, 0)), 3)
			if take <= 0:
				continue
			taken[b.batch_no] = taken.get(b.batch_no, 0) + take
			doc.append("items", {**base, "qty": take / factor, "transfer_qty": take, "stock_qty": take, "batch_no": b.batch_no, "use_serial_batch_fields": 1})
			need = flt(need - take, 3)
			if need <= 0:
				break
		if need > 0 and not only_available:
			doc.append("items", {**base, "qty": need / factor, "transfer_qty": need, "stock_qty": need})


def set_gst(doc):
	"""In-state or out-of-state GST, from the place of supply India Compliance works out."""
	from erpnext.controllers.accounts_controller import get_taxes_and_charges
	from india_compliance.gst_india.utils import get_place_of_supply

	gstin = doc.get("company_gstin") or frappe.db.get_value("Company", doc.company, "gstin") or ""
	place = get_place_of_supply(frappe._dict(doc.as_dict(), company_gstin=gstin), doc.doctype) or ""
	category = "Out-State" if place and gstin and place[:2] != gstin[:2] else "In-State"
	template = frappe.db.get_value("Sales Taxes and Charges Template", {"company": doc.company, "disabled": 0, "tax_category": category})
	if template:
		doc.taxes_and_charges = template
		doc.set("taxes", [])
		for t in get_taxes_and_charges("Sales Taxes and Charges Template", template):
			doc.append("taxes", t)


# ---- design and order ----
def after_specification(doc):
	return [
		step("bom", _("Item and BOM"), "BOM", [(doc.bom, 1)] if doc.bom else [], not doc.bom, lambda: doc.make_item_and_bom()["bom"]),
		quotation_step(doc) if doc.bom else None,
	]


def quotation_step(spec):
	from corrugation_erp.corrugation.doctype.box_specification.box_specification import make_quotation

	def make():
		q = make_quotation(spec.name)
		q.valid_till = add_days(nowdate(), 15)
		set_gst(q)
		return q

	found = parents("Quotation Item", "Quotation", {"corr_box_specification": spec.name})
	return step("quotation", _("Quotation"), "Quotation", found, not submitted(found), make)


def from_specification(doc):
	name = doc.get("corr_box_specification") or doc.get("box_specification")
	spec = frappe.get_doc("Box Specification", name) if name else None
	return after_specification(spec) if spec and spec.docstatus == 1 else []


def after_quotation(doc):
	from erpnext.selling.doctype.quotation.quotation import make_sales_order

	def make():
		so = make_sales_order(doc.name)
		so.delivery_date = add_days(nowdate(), DELIVERY_DAYS)
		for r in so.items:
			r.delivery_date = so.delivery_date
		return so

	found = parents("Sales Order Item", "Sales Order", {"prevdoc_docname": doc.name})
	return [step("order", _("Sales Order"), "Sales Order", found, not submitted(found) and doc.status not in ("Lost", "Ordered"), make)]


def after_order(doc):
	if doc.status in ("Closed", "On Hold"):
		return []
	found = parents("Production Plan Item", "Production Plan", {"sales_order": doc.name})
	open_jobs = submitted(found) or docs("Work Order", {"sales_order": doc.name})
	has_bom = any(frappe.db.exists("BOM", {"item": r.item_code, "is_active": 1, "docstatus": 1}) for r in doc.items)
	return [
		step("plan", _("Production Plan"), "Production Plan", found, has_bom and not open_jobs and flt(doc.per_delivered) < 100, lambda: make_plan(doc)),
		delivery_step(doc),
	]


def delivery_step(order):
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

	def make():
		dn = make_delivery_note(order.name)
		pick_oldest(dn, "warehouse", order.name, only_available=True)
		if not dn.items:
			frappe.throw(_("No finished boxes are free for {0}").format(order.name))
		dn.run_method("calculate_taxes_and_totals")
		return dn

	ready = flt(order.per_delivered) < 100 and any(flt(r.delivered_qty) < flt(r.qty) and usable_batches(r.item_code, r.warehouse, order.name) for r in order.items)
	return step("delivery", _("Delivery Note"), "Delivery Note", parents("Delivery Note Item", "Delivery Note", {"against_sales_order": order.name}), ready, make)


# ---- planning and purchase ----
def make_plan(order):
	from erpnext.manufacturing.doctype.production_plan.production_plan import get_items_for_material_requests
	from erpnext.selling.doctype.sales_order.sales_order import make_production_plan

	s, pp = settings(), make_production_plan(order.name)
	pp.update({"for_warehouse": s.reel_warehouse, "ignore_existing_ordered_qty": 1})
	for r in pp.po_items:
		r.warehouse = s.fg_warehouse
	date = max(getdate(nowdate()), getdate(add_days(order.delivery_date or nowdate(), -3)))
	need, info = {}, {}
	for r in get_items_for_material_requests(pp.as_dict()):
		code = r["item_code"]
		need[code] = need.get(code, 0) + flt(r.get("required_bom_qty") or r.get("quantity"))
		info.setdefault(code, r)
	glue = need.pop(s.glue_item, 0) - in_stock(s.glue_item, default_warehouse(s.glue_item))
	formula = approved_formula()
	if glue > 0 and formula:  # glue is made here, so its powders are bought instead
		for g in formula.ingredients:
			if frappe.get_cached_value("Item", g.item_code, "is_stock_item"):
				need[g.item_code] = need.get(g.item_code, 0) + glue * flt(g.qty_per_100_kg) / 100
	for code, qty in need.items():
		warehouse, item = default_warehouse(code), frappe.get_cached_doc("Item", code)
		short = flt(qty - in_stock(code, warehouse), 3)
		if short <= 0:
			continue
		lot = REEL_ROUND if flt(item.get("corr_gsm")) else 1
		pp.append("mr_items", {
			**info.get(code, {}), "item_code": code, "item_name": item.item_name, "uom": item.stock_uom, "stock_uom": item.stock_uom, "conversion_factor": 1,
			"material_request_type": "Purchase", "quantity": math.ceil(short / lot) * lot, "warehouse": warehouse, "schedule_date": date, "sales_order": order.name,
		})
	return pp


def approved_formula():
	name = frappe.db.get_value("Glue Formulation", {"docstatus": 1, "is_active": 1, "glue_item": settings().glue_item})
	return frappe.get_doc("Glue Formulation", name) if name else None


def after_plan(doc):
	requests = parents("Material Request Item", "Material Request", {"production_plan": doc.name})
	jobs = docs("Work Order", {"production_plan": doc.name})
	return [
		step("request", _("Material Request"), "Material Request", requests, bool(doc.mr_items) and not requests, lambda: make_requests(doc)),
		step("work_order", _("Work Order"), "Work Order", jobs, not jobs, lambda: make_work_orders(doc)),
	]


def make_requests(doc):
	doc.make_material_request()
	found = parents("Material Request Item", "Material Request", {"production_plan": doc.name})
	if not found:
		frappe.throw(_("Nothing is left to request for {0}").format(doc.name))
	frappe.clear_messages()
	return found[0][0]


def make_work_orders(doc):
	s = settings()
	doc.make_work_order()
	found = docs("Work Order", {"production_plan": doc.name})
	if not found:
		frappe.throw(_("The work order could not be created from {0}").format(doc.name))
	for name, _status in found:
		wo = frappe.get_doc("Work Order", name)
		wo.update({"wip_warehouse": s.wip_warehouse, "fg_warehouse": s.fg_warehouse, "scrap_warehouse": s.scrap_warehouse})
		for r in wo.required_items:
			r.source_warehouse = default_warehouse(r.item_code) or r.source_warehouse
		wo.save()
	frappe.clear_messages()
	return found[-1][0]


def after_request(doc):
	from erpnext.stock.doctype.material_request.material_request import make_purchase_order

	if doc.material_request_type != "Purchase":
		return []
	found = parents("Purchase Order Item", "Purchase Order", {"material_request": doc.name})
	return [step("purchase", _("Purchase Order"), "Purchase Order", found, flt(doc.per_ordered) < 100 and doc.status != "Stopped", lambda: make_purchase_order(doc.name))]


def after_purchase(doc):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	found = parents("Purchase Receipt Item", "Purchase Receipt", {"purchase_order": doc.name})
	return [step("receipt", _("Purchase Receipt"), "Purchase Receipt", found, flt(doc.per_received) < 100 and doc.status not in ("Closed", "On Hold"), lambda: make_purchase_receipt(doc.name))]


def after_receipt(doc):
	from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice

	if doc.is_return:
		return []
	if doc.docstatus == 0:
		return [inspection_step(doc, "Incoming", [r for r in doc.items if frappe.get_cached_value("Item", r.item_code, "inspection_required_before_purchase")])]
	found = parents("Purchase Invoice Item", "Purchase Invoice", {"purchase_receipt": doc.name})
	return [step("bill", _("Purchase Invoice"), "Purchase Invoice", found, flt(doc.per_billed) < 100 and doc.status != "Closed", lambda: make_purchase_invoice(doc.name))]


def inspection_step(doc, kind, rows):
	missing = [r for r in rows if not r.quality_inspection]
	found = docs("Quality Inspection", {"reference_type": doc.doctype, "reference_name": doc.name})

	def make():
		r = missing[0]
		qi = frappe.new_doc("Quality Inspection")
		qi.update({
			"inspection_type": kind, "reference_type": doc.doctype, "reference_name": doc.name, "item_code": r.item_code, "sample_size": 1, "inspected_by": frappe.session.user, "report_date": nowdate(),
			"company": doc.company, "child_row_reference": r.name, "batch_no": r.get("batch_no"), "quality_inspection_template": frappe.db.get_value("Item", r.item_code, "quality_inspection_template"),
		})
		qi.get_quality_inspection_template()
		return qi

	return step("inspection", _("Quality Inspection"), "Quality Inspection", found, bool(missing), make) if missing or any(s == 0 for _n, s in found) else None


def after_inspection(doc):
	if doc.reference_type not in ("Purchase Receipt", "Stock Entry") or not frappe.db.exists(doc.reference_type, doc.reference_name):
		return []
	ref = frappe.get_doc(doc.reference_type, doc.reference_name)
	if not applies(ref) or ref.docstatus == 2:
		return []
	more = [s for s in steps(ref) if s.key == "inspection"]
	return [*more, step("back", _(ref.doctype), ref.doctype, [(ref.name, ref.docstatus)], False, None)]


# ---- production ----
def after_work_order(doc):
	if doc.status in ("Stopped", "Closed"):
		return []
	order = frappe.get_doc("Sales Order", doc.sales_order) if doc.sales_order else None
	return [
		glue_step(doc), issue_step(doc), card_step(doc), finish_step(doc),
		delivery_step(order) if order and order.docstatus == 1 and flt(doc.produced_qty) else None, wastage_step(doc),
	]


def glue_step(wo):
	s = settings()
	row = next((r for r in wo.required_items if r.item_code == s.glue_item), None)
	if not row:
		return None
	store = row.source_warehouse or default_warehouse(row.item_code)
	short = flt(row.required_qty) - flt(row.transferred_qty) - in_stock(row.item_code, store)
	formula = approved_formula()

	def make():
		stocked = [g.item_code for g in formula.ingredients if frappe.get_cached_value("Item", g.item_code, "is_stock_item")]
		qty = math.ceil(short)
		return frappe.get_doc({
			"doctype": "Glue Batch", "formulation": formula.name, "company": wo.company, "posting_date": nowdate(), "planned_qty": qty, "actual_qty": qty, "work_order": wo.name,
			"production_line": frappe.db.get_value("Box Specification", wo.corr_box_specification, "production_line"),
			"source_warehouse": default_warehouse(stocked[0]) if stocked else None, "target_warehouse": store,
		})

	open_job = flt(wo.material_transferred_for_manufacturing) < flt(wo.qty)
	return step("glue", _("Glue Batch"), "Glue Batch", docs("Glue Batch", {"work_order": wo.name}), short > 0.001 and open_job and bool(formula), make)


def entries(wo, purpose):
	return docs("Stock Entry", {"work_order": wo.name, "purpose": purpose, "is_return": 0})


def issue_step(wo):
	from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry

	left = flt(wo.qty) - flt(wo.material_transferred_for_manufacturing)

	def make():
		se = frappe.get_doc(make_stock_entry(wo.name, "Material Transfer for Manufacture", left))
		pick_oldest(se, "s_warehouse", wo.sales_order)
		return se

	return step("issue", _("Material Issue (Stock Entry)"), "Stock Entry", entries(wo, "Material Transfer for Manufacture"), left > 0 and not wo.skip_transfer and wo.status != "Completed", make)


def card_step(wo):
	cards = frappe.get_all("Job Card", {"work_order": wo.name, "docstatus": ["<", 2], "is_corrective_job_card": 0}, ["name", "docstatus", "operation"], order_by="sequence_id, creation, name")
	card = next((c for c in cards if c.docstatus == 0), None)
	if card:
		return step("card", _("Job Card, {0}").format(card.operation), "Job Card", [(card.name, 0)], False, None)
	return step("card", _("Job Card"), "Job Card", [(cards[-1].name, 1)], False, None) if cards else None


def finish_step(wo):
	from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry

	waiting = frappe.db.exists("Job Card", {"work_order": wo.name, "docstatus": 0, "is_corrective_job_card": 0})
	issued = wo.skip_transfer or flt(wo.material_transferred_for_manufacturing) > flt(wo.produced_qty)
	left = (flt(wo.qty) if wo.skip_transfer else min(flt(wo.qty), flt(wo.material_transferred_for_manufacturing))) - flt(wo.produced_qty) - flt(wo.process_loss_qty)
	return step(
		"finish", _("Finished Boxes (Stock Entry)"), "Stock Entry", entries(wo, "Manufacture"), bool(issued and not waiting and left > 0),
		lambda: frappe.get_doc(make_stock_entry(wo.name, "Manufacture", left)),
	)


def wastage_step(wo):
	def make():
		paper = frappe.db.sql(
			"""select sum(d.transfer_qty) from `tabStock Entry Detail` d join `tabStock Entry` e on e.name = d.parent join `tabItem` i on i.name = d.item_code
			where e.work_order = %s and e.purpose = 'Material Transfer for Manufacture' and e.is_return = 0 and e.docstatus = 1 and i.corr_gsm > 0""", wo.name)[0][0]
		return frappe.get_doc({
			"doctype": "Production Wastage", "work_order": wo.name, "company": wo.company, "posting_date": nowdate(), "input_kg": flt(paper, 1), "target_warehouse": settings().scrap_warehouse,
			"operation": wo.operations[0].operation if wo.operations else None, "workstation": wo.operations[0].workstation if wo.operations else None,
		})

	found = docs("Production Wastage", {"work_order": wo.name})
	return step("wastage", _("Production Wastage"), "Production Wastage", found, flt(wo.produced_qty) > 0 and not found, make)


def job(doc):
	return frappe.get_doc("Work Order", doc.work_order) if doc.get("work_order") else None


def after_card(doc):
	wo = job(doc)
	if not wo or wo.docstatus != 1:
		return []
	cards = card_step(wo)
	return [cards if cards and cards.state == "draft" else None, finish_step(wo)]


def after_stock_entry(doc):
	wo = job(doc)
	if doc.docstatus == 0:
		rows = [r for r in doc.items if r.is_finished_item] if doc.purpose == "Manufacture" and doc.inspection_required else []
		return [inspection_step(doc, "In Process", rows)] if rows else []
	if not wo or wo.docstatus != 1 or doc.get("is_return"):
		return []
	if doc.purpose == "Material Transfer for Manufacture":
		return [card_step(wo), finish_step(wo)]
	if doc.purpose == "Manufacture":
		return [s for s in after_work_order(wo) if s and s.key in ("delivery", "wastage")]
	return []


def after_glue(doc):
	wo = job(doc)
	return [issue_step(wo), card_step(wo)] if wo and wo.docstatus == 1 else []


def after_wastage(doc):
	yard = settings().scrap_warehouse
	stock = frappe.get_all("Bin", {"warehouse": yard, "actual_qty": [">", 0]}, ["item_code", "actual_qty"])

	def make():
		return frappe.get_doc({
			"doctype": "Scrap Bale", "company": doc.company, "posting_date": nowdate(), "source_warehouse": yard, "items": [{"scrap_item": b.item_code, "weight_kg": b.actual_qty} for b in stock],
		})

	return [step("bale", _("Scrap Bale"), "Scrap Bale", [], bool(stock), make)]


def after_bale(doc):
	def make():
		return frappe.get_doc({
			"doctype": "Sales Invoice", "company": doc.company, "update_stock": 1, "posting_date": nowdate(),
			"items": [{"item_code": doc.bale_item, "qty": doc.net_weight, "warehouse": doc.target_warehouse, "batch_no": doc.batch_no, "use_serial_batch_fields": 1}],
		})

	found = parents("Sales Invoice Item", "Sales Invoice", {"batch_no": doc.batch_no}) if doc.batch_no else []
	return [step("scrap_sale", _("Sales Invoice"), "Sales Invoice", found, not found, make)]


# ---- dispatch and money ----
def after_delivery(doc):
	if doc.is_return:
		return []
	return [trip_step(doc), invoice_step(doc)]


def trip_step(dn):
	from erpnext.stock.doctype.delivery_note.delivery_note import make_delivery_trip

	def make():
		trip = make_delivery_trip(dn.name)
		trip.update({"company": dn.company, "departure_time": now_datetime()})
		for r in trip.delivery_stops:
			r.corr_pod_status = "Pending"
		return trip

	found = parents("Delivery Stop", "Delivery Trip", {"delivery_note": dn.name})
	return step("trip", _("Delivery Trip"), "Delivery Trip", found, not found, make)


def invoice_step(dn):
	from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

	found = parents("Sales Invoice Item", "Sales Invoice", {"delivery_note": dn.name})
	return step("invoice", _("Sales Invoice"), "Sales Invoice", found, flt(dn.per_billed) < 100 and dn.status != "Closed", lambda: make_sales_invoice(dn.name))


def after_trip(doc):
	from corrugation_erp.trip import make_transporter_bill

	def gate():
		return frappe.get_doc({
			"doctype": "Vehicle Gate Entry", "direction": "Outward", "company": doc.company, "vehicle_no": doc.vehicle, "driver_name": doc.driver_name, "transporter": doc.corr_transporter, "purpose": "Sales Dispatch",
			"in_time": now_datetime(), "reference_doctype": doc.doctype, "reference_name": doc.name, "challan_no": doc.delivery_stops[0].delivery_note if doc.delivery_stops else None,
			"declared_qty": doc.corr_total_weight, "verified_qty": doc.corr_total_weight,
		})

	gates = docs("Vehicle Gate Entry", {"reference_doctype": doc.doctype, "reference_name": doc.name})
	out = [step("gate", _("Vehicle Gate Entry"), "Vehicle Gate Entry", gates, not gates, gate)]
	notes = [frappe.get_doc("Delivery Note", r.delivery_note) for r in doc.delivery_stops if r.delivery_note]
	bills = [s for s in map(invoice_step, notes) if s]
	out.append(next((s for s in bills if s.state != "done"), bills[0] if bills else None))
	if doc.corr_ownership == "Hired":
		found = docs("Purchase Invoice", {"corr_delivery_trip": doc.name})
		ready = doc.corr_lr_no and all(r.corr_pod_status in ("Delivered", "Delivered with Exception") for r in doc.delivery_stops)
		out.append(step("transporter", _("Transporter Bill"), "Purchase Invoice", found, bool(ready) and not found, lambda: make_transporter_bill(doc.name)))
	return out


def after_invoice(doc):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	if doc.is_return:
		return []
	sales = doc.doctype == "Sales Invoice"
	cheques = docs("Post Dated Cheque", {"reference_doctype": doc.doctype, "reference_name": doc.name, "status": ["not in", ["Bounced", "Cancelled"]]})
	due = flt(doc.outstanding_amount) > 0 and not cheques  # a cheque in hand makes its own payment entry
	bank = frappe.db.get_value("Company", doc.company, "default_bank_account")

	def cheque():
		return frappe.get_doc({
			"doctype": "Post Dated Cheque", "direction": "Received" if sales else "Issued", "company": doc.company, "party_type": "Customer" if sales else "Supplier", "party": doc.customer if sales else doc.supplier,
			"amount": doc.outstanding_amount, "received_date": nowdate(), "reference_doctype": doc.doctype, "reference_name": doc.name, "bank_account": bank,
		})

	paid = parents("Payment Entry Reference", "Payment Entry", {"reference_doctype": doc.doctype, "reference_name": doc.name})
	return [
		step("payment", _("Payment Entry"), "Payment Entry", paid, due, lambda: get_payment_entry(doc.doctype, doc.name)),
		step("cheque", _("Post Dated Cheque"), "Post Dated Cheque", cheques, due, cheque),
	]


FLOW = {
	"Box Specification": after_specification, "BOM": from_specification, "Sample Request": from_specification, "Quotation": after_quotation, "Sales Order": after_order,
	"Production Plan": after_plan, "Material Request": after_request, "Purchase Order": after_purchase, "Purchase Receipt": after_receipt, "Quality Inspection": after_inspection, "Purchase Invoice": after_invoice,
	"Work Order": after_work_order, "Glue Batch": after_glue, "Stock Entry": after_stock_entry, "Job Card": after_card, "Production Wastage": after_wastage, "Scrap Bale": after_bale,
	"Delivery Note": after_delivery, "Delivery Trip": after_trip, "Sales Invoice": after_invoice,
}
