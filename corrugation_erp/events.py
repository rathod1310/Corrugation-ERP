"""Rules added to standard ERPNext documents. All of them stop at `applies(doc)` for other companies."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from corrugation_erp.utils import applies, settings, stock_batches

BOX_FIELDS = {
	"box_length": "length_mm", "box_width": "width_mm", "box_height": "height_mm", "blank_length": "blank_length_mm",
	"blank_width": "blank_width_mm", "box_weight_per_unit": "net_weight",
}


# ---- valuation (CR-01) ----
def validate_item(doc, method=None):
	s = settings()
	if not (s.company and s.enforce_fifo_valuation) or doc.valuation_method in (None, "", "FIFO"):
		return
	before = doc.get_doc_before_save()
	if not before or before.valuation_method != doc.valuation_method:
		frappe.throw(_("{0} valuation is blocked. Stock is valued on FIFO only.").format(doc.valuation_method))


def validate_stock_settings(doc, method=None):
	s = settings()
	if s.company and s.enforce_fifo_valuation and (doc.valuation_method != "FIFO" or cint(doc.do_not_use_batchwise_valuation)):
		frappe.throw(_("Stock valuation must stay on FIFO with batch-wise cost layers (Corrugation Settings)"))


# ---- reels ----
def purchase_receipt_submit(doc, method=None):
	"""Copy reel details to the batch each receipt row created."""
	if not applies(doc) or doc.is_return:
		return
	for row in doc.items:
		item = frappe.get_cached_doc("Item", row.item_code)
		if not item.has_batch_no:
			continue
		row_status = "Released"
		if row.quality_inspection:
			row_status = "Released" if frappe.db.get_value("Quality Inspection", row.quality_inspection, "status") == "Accepted" else "Hold"
		for batch, qty in row_batches(row):
			frappe.db.set_value("Batch", batch, {
				"corr_inward_date": doc.posting_date, "corr_supplier_reel_no": row.get("corr_supplier_reel_no"), "supplier": doc.supplier,
				"corr_inward_weight": qty, "corr_gsm": item.get("corr_gsm"), "corr_bf": item.get("corr_bf"),
				"corr_deckle_mm": item.get("corr_deckle_mm"), "corr_location": row.get("corr_location"), "corr_quality_status": row_status,
			})


def row_batches(row):
	bundle = row.get("serial_and_batch_bundle") or frappe.db.get_value(row.doctype, row.name, "serial_and_batch_bundle")
	if bundle:
		return [
			(e.batch_no, abs(flt(e.qty)))
			for e in frappe.get_all("Serial and Batch Entry", {"parent": bundle}, ["batch_no", "qty"]) if e.batch_no
		]
	return [(row.batch_no, flt(row.get("transfer_qty") or row.get("stock_qty") or row.qty))] if row.get("batch_no") else []


def stock_entry_submit(doc, method=None):
	"""Boxes and bales age from the day they were made."""
	if applies(doc) and doc.purpose in ("Manufacture", "Repack"):
		for row in doc.items:
			if row.is_finished_item:
				for batch, _qty in row_batches(row):
					frappe.db.set_value("Batch", batch, {"corr_inward_date": doc.posting_date, "manufacturing_date": doc.posting_date})


def outward_rows(doc):
	"""(item, warehouse, batch, qty) leaving stock. Material already issued to a job is out of scope: it belongs to that job."""
	if doc.doctype == "Stock Entry":
		if doc.purpose in ("Manufacture", "Repack", "Disassemble") or doc.get("is_return"):
			return []
		wip = settings().wip_warehouse
		rows = [(r, r.s_warehouse) for r in doc.items if r.s_warehouse and r.s_warehouse != wip]
	else:
		if doc.get("is_return"):
			return []
		rows = [(r, r.warehouse) for r in doc.items if r.get("warehouse")]
	return [(r.item_code, warehouse, batch, qty, r) for r, warehouse in rows for batch, qty in row_batches(r)]


def fifo_violations(doc):
	used = {}
	rows = outward_rows(doc)
	for item, warehouse, batch, qty, _row in rows:
		used[(item, warehouse, batch)] = used.get((item, warehouse, batch), 0) + qty
	out = []
	for (item, warehouse, batch), _qty in used.items():
		chosen = frappe.db.get_value("Batch", batch, ["corr_inward_date", "manufacturing_date", "creation", "corr_reserved_sales_order"], as_dict=True)
		if chosen.corr_reserved_sales_order and chosen.corr_reserved_sales_order == voucher_sales_order(doc):
			continue  # CR-06: reel reserved for this order
		chosen_date = frappe.utils.getdate(chosen.corr_inward_date or chosen.manufacturing_date or chosen.creation)
		for b in stock_batches(item, warehouse):
			if b.inward >= chosen_date:
				break
			if b.batch_no == batch or b.corr_reserved_sales_order or b.corr_quality_status in ("Hold", "Rejected"):
				continue
			left = b.qty - used.get((item, warehouse, b.batch_no), 0)
			if left > 0.01:
				out.append(frappe._dict(item_code=item, warehouse=warehouse, selected_batch=batch, oldest_batch=b.batch_no, oldest_qty=left))
				break
	return out


def voucher_sales_order(doc):
	if doc.get("work_order"):
		return frappe.db.get_value("Work Order", doc.work_order, "sales_order")
	return next((r.get("against_sales_order") for r in doc.items if r.get("against_sales_order")), None)


def check_batches(doc):
	order = voucher_sales_order(doc)
	rejected = {doc.get("to_warehouse")} if doc.doctype == "Stock Entry" and doc.purpose == "Material Transfer" else set()
	for item, _wh, batch, _qty, row in outward_rows(doc):
		b = frappe.db.get_value("Batch", batch, ["corr_quality_status", "corr_reserved_sales_order"], as_dict=True)
		if b.corr_quality_status in ("Hold", "Rejected") and not (rejected - {None}) and not doc.get("is_return"):
			frappe.throw(_("Row {0}: {1} is on quality status {2} and cannot be issued").format(row.idx, batch, b.corr_quality_status))
		if b.corr_reserved_sales_order and b.corr_reserved_sales_order != order:
			frappe.throw(_("Row {0}: {1} is reserved for {2}").format(row.idx, batch, b.corr_reserved_sales_order))


def fifo_on_update(doc, method=None):
	"""Draft saved: warn, and raise one approval request per out-of-sequence reel."""
	if doc.docstatus != 0 or not applies(doc) or not settings().enforce_fifo_sequence:
		return
	for v in fifo_violations(doc):
		if not exception_status(doc, v):
			frappe.get_doc({"doctype": "FIFO Exception", "voucher_type": doc.doctype, "voucher_no": doc.name, "reason_code": doc.get("corr_fifo_reason"), **v}).insert(ignore_permissions=True)
		frappe.msgprint(
			_("{0} is not the oldest lot of {1}. {2} came in earlier and has {3} left. Approval is needed before submitting.").format(
				v.selected_batch, v.item_code, v.oldest_batch, flt(v.oldest_qty, 2)
			),
			title=_("FIFO sequence"), indicator="orange",
		)


def exception_status(doc, v):
	return frappe.db.get_value(
		"FIFO Exception", {"voucher_type": doc.doctype, "voucher_no": doc.name, "selected_batch": v.selected_batch, "warehouse": v.warehouse}, "status",
		order_by="creation desc",
	)


def fifo_before_submit(doc, method=None):
	if not applies(doc):
		return
	check_batches(doc)
	if not settings().enforce_fifo_sequence:
		return
	for v in fifo_violations(doc):
		if exception_status(doc, v) != "Approved":
			frappe.throw(
				_("FIFO: issue {0} before {1}, or get the FIFO Exception for {2} approved.").format(v.oldest_batch, v.selected_batch, doc.name),
				title=_("Not the oldest lot"),
			)


# ---- sales ----
def sales_order_validate(doc, method=None):
	if not applies(doc):
		return
	set_freight_term(doc)
	spec = next((r.get("corr_box_specification") for r in doc.items if r.get("corr_box_specification")), None)
	if spec:
		values = frappe.db.get_value("Box Specification", spec, [*BOX_FIELDS.values(), "ply", "box_style", "joint_type", "print_colours", "bom"], as_dict=True)
		for target, source in BOX_FIELDS.items():
			if doc.meta.has_field(target):
				doc.set(target, values[source])
		style = frappe.db.get_value("Box Style", values.box_style, "sales_order_style")
		colours = cint(values.print_colours)
		for field, value in (("box_ply", f"{values.ply} Ply"), ("box_style", style), ("joint", values.joint_type), ("printing", f"{colours} Colour" if colours else "Plain")):
			df = doc.meta.get_field(field)
			if df and value in (df.options or "").split("\n"):
				doc.set(field, value)


def sales_order_before_submit(doc, method=None):
	if not applies(doc):
		return
	if not doc.corr_freight_term:
		frappe.throw(_("Select a Freight Term before releasing the order"))
	for r in doc.items:
		spec = r.get("corr_box_specification") or frappe.db.get_value("Item", r.item_code, "corr_box_specification")
		if spec and frappe.db.get_value("Box Specification", spec, "docstatus") != 1:
			frappe.throw(_("Row {0}: specification {1} is not an approved revision").format(r.idx, spec))


def set_freight_term(doc, method=None):
	if doc.meta.has_field("corr_freight_term") and not doc.corr_freight_term and doc.get("customer"):
		doc.corr_freight_term = frappe.db.get_value("Customer", doc.customer, "corr_freight_term")


def delivery_note_before_submit(doc, method=None):
	if applies(doc) and not doc.is_return and not doc.corr_freight_term:
		frappe.throw(_("Dispatch cannot be released without a Freight Term"))
	fifo_before_submit(doc)


def delivery_note_validate(doc, method=None):
	if applies(doc):
		set_freight_term(doc)


# ---- production ----
def work_order_validate(doc, method=None):
	if not applies(doc) or not doc.bom_no:
		return
	doc.corr_box_specification = frappe.db.get_value("BOM", doc.bom_no, "corr_box_specification")
	if doc.corr_box_specification and doc.docstatus == 0 and frappe.db.get_value("Box Specification", doc.corr_box_specification, "docstatus") != 1:
		frappe.throw(_("{0} is not the approved design revision").format(doc.corr_box_specification))


def job_card_submit(doc, method=None):
	if not applies(doc) or not doc.get("corr_tool"):
		return
	tool = frappe.get_doc("Plate and Die", doc.corr_tool)
	if tool.status != "Active":
		frappe.throw(_("{0} is {1}").format(tool.name, _(tool.status)))
	tool.append("usage_log", {"usage_date": doc.posting_date, "job_card": doc.name, "impressions": cint(doc.total_completed_qty)})
	tool.save(ignore_permissions=True)


def job_card_cancel(doc, method=None):
	if doc.get("corr_tool"):
		tool = frappe.get_doc("Plate and Die", doc.corr_tool)
		tool.set("usage_log", [r for r in tool.usage_log if r.job_card != doc.name])
		tool.save(ignore_permissions=True)


# ---- transporter bill (TM-19) ----
def purchase_invoice_before_submit(doc, method=None):
	if not applies(doc) or not doc.get("corr_delivery_trip"):
		return
	trip = frappe.get_doc("Delivery Trip", doc.corr_delivery_trip)
	from corrugation_erp.trip import billable_freight, check_billable

	check_billable(trip)
	if doc.supplier != trip.corr_transporter:
		frappe.throw(_("The trip was run by {0}").format(trip.corr_transporter))
	other = frappe.db.get_value("Purchase Invoice", {"corr_delivery_trip": trip.name, "docstatus": 1, "name": ["!=", doc.name]})
	if other:
		frappe.throw(_("Trip {0} is already billed in {1}").format(trip.name, other))
	if flt(doc.net_total) > billable_freight(trip) + 0.5:
		frappe.throw(_("Billed freight {0} is more than the agreed {1}").format(doc.net_total, billable_freight(trip)))
