"""Data for the /production-view page. Read only; follows the user's Work Order permission. No costs are sent."""

import frappe
from frappe import _
from frappe.utils import cint, flt


@frappe.whitelist(methods=["GET"])
def get_jobs():
	return frappe.get_list(
		"Work Order", {"docstatus": 1},
		["name", "production_item", "item_name", "qty", "produced_qty", "status", "company", "sales_order"],
		order_by="creation desc", limit=200,
	)


@frappe.whitelist(methods=["GET"])
def get_data(work_order):
	wo = frappe.get_doc("Work Order", work_order)
	wo.check_permission("read")
	if wo.docstatus != 1:
		frappe.throw(_("Only submitted Work Orders are shown"))
	order = frappe.db.get_value("Sales Order", wo.sales_order, ["customer", "delivery_date"], as_dict=True) if wo.sales_order else None
	reels, returned = get_reels(wo)
	return {
		"work_order": wo.name, "status": wo.status, "company": wo.company, "item": wo.production_item, "item_name": wo.item_name,
		"qty": flt(wo.qty), "produced": flt(wo.produced_qty), "sales_order": wo.sales_order, "bom": wo.bom_no,
		"customer": order and order.customer, "due": order and order.delivery_date,
		"delivered": get_delivered(wo), "box": get_box(wo), "stages": get_stages(wo), "reels": reels, "paper": get_paper(wo, reels, returned),
		"fifo_exceptions": frappe.db.sql(
			"""select x.name, x.selected_batch, x.oldest_batch, x.status, x.reason_code from `tabFIFO Exception` x
			join `tabStock Entry` se on se.name = x.voucher_no and x.voucher_type = 'Stock Entry' where se.work_order = %s and se.docstatus < 2""", wo.name, as_dict=True),
		"now": frappe.utils.now(),
	}


def get_stages(wo):
	stages = frappe.get_all(
		"Job Card", {"work_order": wo.name, "docstatus": ["<", 2], "is_corrective_job_card": 0},
		["name", "operation", "workstation", "status", "docstatus", "for_quantity", "total_completed_qty", "total_time_in_mins", "time_required", "actual_start_date", "actual_end_date", "corr_tool"],
		order_by="sequence_id, name",
	)
	waste = dict(frappe.db.sql("select operation, sum(total_kg) from `tabProduction Wastage` where docstatus = 1 and work_order = %s group by operation", wo.name))
	seen = set()
	for s in stages:
		s.logs = frappe.get_all("Job Card Time Log", {"parent": s.name, "from_time": ["is", "set"]}, ["from_time", "to_time", "completed_qty"], order_by="from_time")
		s.waste_kg = 0 if s.operation in seen else flt(waste.get(s.operation))
		seen.add(s.operation)
		s.state = "done" if s.docstatus == 1 else "running" if any(not log.to_time for log in s.logs) else "started" if s.logs else "waiting"
	return stages


def get_reels(wo):
	"""Paper issued to the job, one row per reel, with what came back."""
	rows = frappe.db.sql(
		"""select e.batch_no, d.item_code, i.corr_gsm gsm, i.corr_bf bf, se.is_return, sum(abs(e.qty)) kg, b.corr_supplier_reel_no supplier_reel, b.corr_inward_date inward
		from `tabStock Entry` se join `tabStock Entry Detail` d on d.parent = se.name join `tabItem` i on i.name = d.item_code
		join `tabSerial and Batch Entry` e on e.parent = d.serial_and_batch_bundle join `tabBatch` b on b.name = e.batch_no
		where se.work_order = %s and se.docstatus = 1 and se.purpose = 'Material Transfer for Manufacture' and i.corr_gsm > 0
		group by e.batch_no, d.item_code, se.is_return order by d.item_code, b.corr_inward_date, e.batch_no""",
		wo.name, as_dict=True,
	)
	reels = {}
	for r in rows:
		reel = reels.setdefault(r.batch_no, frappe._dict(r, kg=0, returned=0))
		reel["returned" if r.is_return else "kg"] += flt(r.kg)
	return list(reels.values()), sum(r.returned for r in reels.values())


def get_paper(wo, reels, returned):
	consumed = flt(frappe.db.sql(
		"""select sum(d.transfer_qty) from `tabStock Entry` se join `tabStock Entry Detail` d on d.parent = se.name join `tabItem` i on i.name = d.item_code
		where se.work_order = %s and se.docstatus = 1 and se.purpose = 'Manufacture' and i.corr_gsm > 0 and ifnull(d.s_warehouse, '') != ''""", wo.name)[0][0])
	scrap = frappe.db.sql(
		"""select i.item_name label, sum(d.weight_kg) kg from `tabProduction Wastage` w join `tabProduction Wastage Item` d on d.parent = w.name join `tabItem` i on i.name = d.scrap_item
		where w.docstatus = 1 and w.work_order = %s group by d.scrap_item, i.item_name order by kg desc""", wo.name, as_dict=True)
	good = flt(frappe.db.get_value("Item", wo.production_item, "weight_per_unit")) * flt(wo.produced_qty)
	return {"issued": sum(r.kg for r in reels), "returned": returned, "consumed": consumed, "good": good, "scrap": scrap, "scrap_total": sum(flt(s.kg) for s in scrap)}


def get_delivered(wo):
	if not wo.sales_order:
		return 0
	return flt(frappe.db.sql(
		"""select sum(d.stock_qty) from `tabDelivery Note` dn join `tabDelivery Note Item` d on d.parent = dn.name
		where dn.docstatus = 1 and dn.is_return = 0 and d.against_sales_order = %s and d.item_code = %s""", (wo.sales_order, wo.production_item))[0][0])


def get_box(wo):
	name = wo.get("corr_box_specification")
	if not name:
		return None
	spec = frappe.get_doc("Box Specification", name)
	s = frappe.get_cached_doc("Corrugation Settings")
	heights = {f.name: f.height_mm for f in frappe.get_all("Flute Type", fields=["name", "height_mm"])}
	fields = ("name", "box_name", "box_style", "ply", "joint_type", "length_mm", "width_mm", "height_mm", "blank_length_mm", "blank_width_mm", "second_length_mm", "second_width_mm", "deckle_mm", "ups", "trim_percent", "net_weight", "bursting_strength")
	return {
		**{f: spec.get(f) for f in fields}, "colours": cint(spec.print_colours), "joint_flap": flt(s.joint_flap_mm),
		"layers": [{"position": d.position, "gsm": d.gsm, "bf": d.bf, "flute": d.flute, "paper": d.paper_item, "height": heights.get(d.flute)} for d in spec.layers],
	}
