"""One complete order, enquiry to cash, on the demo company. Each stage commits and is skipped once done.

bench --site <site> execute corrugation_erp.demo.flow.run"""

import json
import math

import frappe
from frappe.utils import flt, getdate

from corrugation_erp import machine
from corrugation_erp.corrugation.doctype.box_specification.box_specification import make_quotation
from corrugation_erp.demo.setup import COMPANY, W, add, paper

KEY = "corrugation_demo_flow"
CUSTOMER = "Demo Foods Pvt Ltd"
QTY = 5000


def state():
	return frappe._dict(json.loads(frappe.db.get_default(KEY) or "{}"))


def run(upto=None):
	stages = [specifications, opening_stock, enquiry_to_order, plan_and_purchase, receive_reels, supplier_bills, glue_kitchen, issue_material, production, finish, scrap_to_sale, dispatch, invoice_and_collect, complaint, design_revision, payroll]
	for stage in stages:
		s = state()
		if stage.__name__ not in s:
			frappe.flags.message_log = []
			s[stage.__name__] = stage(s)
			frappe.db.set_default(KEY, json.dumps(s, default=str))
			frappe.db.commit()
			print("done", stage.__name__, json.dumps(s[stage.__name__], default=str))
		if stage.__name__ == upto:
			break
	return state()


def stamp(doc, date, time="11:00:00"):
	if doc.meta.has_field("set_posting_time"):
		doc.set_posting_time = 1
	for field in ("posting_date", "transaction_date"):
		if doc.meta.has_field(field):
			doc.set(field, date)
	if doc.meta.has_field("posting_time"):
		doc.posting_time = time
	for field, kind in (("selling_price_list", "selling"), ("buying_price_list", "buying")):
		if doc.meta.has_field(field) and not doc.get(field):
			doc.set(field, frappe.db.get_value("Price List", {kind: 1, "enabled": 1}))
	return doc


def post(doc):
	doc = frappe.get_doc(doc) if isinstance(doc, dict) and not hasattr(doc, "insert") else doc
	if doc.is_new():
		doc.insert()
	doc.submit()
	return doc.name


def gst(doc, kind):
	doc.taxes_and_charges = f"{'Output' if kind == 'Sales' else 'Input'} GST In-state - SP"
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	doc.set("taxes", [])
	for t in get_taxes_and_charges(f"{kind} Taxes and Charges Template", doc.taxes_and_charges):
		doc.append("taxes", t)


# ---- 1. every box type ----
def specifications(s):
	k = lambda gsm, bf, d: paper("Kraft", gsm, bf, d)
	three = lambda d, flute="B": [("Top Liner", k(150, 20, d), None), ("Flute 1", k(120, 18, d), flute), ("Bottom Liner", k(150, 20, d), None)]
	five = lambda d: [("Top Liner", paper("Golden Kraft", 150, 22, d), None), ("Flute 1", k(120, 18, d), "B"), ("Middle Liner", k(150, 20, d), None), ("Flute 2", k(120, 18, d), "C"), ("Bottom Liner", k(150, 20, d), None)]
	seven = lambda d: [("Liner 1", k(180, 22, d), None), ("Flute 1", k(120, 18, d), "C"), ("Liner 2", k(150, 20, d), None), ("Flute 2", k(120, 18, d), "B"), ("Liner 3", k(150, 20, d), None), ("Flute 3", k(120, 18, d), "C"), ("Liner 4", k(180, 22, d), None)]
	mailer = [("Top Liner", paper("White Top", 140, 18, 1100), None), ("Flute 1", k(120, 18, 1100), "E"), ("Bottom Liner", k(150, 20, 1100), None)]
	# name, style, L, W, H, layers, deckle, line, joint, colours, customer
	boxes = [
		("Biscuit Carton 5 Ply", "RSC", 400, 300, 300, five(1300), 1300, "Automated", "Glued", 2, CUSTOMER),
		("Snack Carton 3 Ply", "RSC", 350, 250, 250, three(1100), 1100, "Automated", "Glued", 1, CUSTOMER),
		("Open Top Bin", "Half Slotted (HSC)", 500, 400, 300, three(1100, "C"), 1100, "Manual", "Stitched", 0, CUSTOMER),
		("Motor Carton Full Overlap", "Full Overlap (FOL)", 450, 300, 250, five(1300), 1300, "Automated", "Stitched", 1, "Demo Appliances Ltd"),
		("Garment Box with Lid", "Tray and Lid", 400, 300, 100, three(1100), 1100, "Manual", "Stitched", 1, "Demo Appliances Ltd"),
		("Fruit Tray", "Tray", 400, 300, 100, three(1100), 1100, "Manual", "Self Locking", 1, CUSTOMER),
		("E-commerce Mailer", "Die Cut Mailer", 250, 200, 80, mailer, 1100, "Manual", "Self Locking", 1, "Demo Appliances Ltd"),
		("Long Tube Pack", "Five Panel Folder", 900, 100, 80, three(1300), 1300, "Manual", "Glued", 0, "Demo Appliances Ltd"),
		("Pallet Layer Pad", "Pad / Sheet", 1000, 500, 0, three(1100), 1100, "Automated", "Self Locking", 0, CUSTOMER),
		("Machine Carton 7 Ply", "RSC", 700, 500, 600, seven(1300), 1300, "Manual", "Stitched", 1, "Demo Appliances Ltd"),
	]
	out = {}
	for name, style, l, w, h, layers, deckle, line, joint, colours, customer in boxes:
		doc = frappe.new_doc("Box Specification")
		doc.update({
			"box_name": name, "customer": customer, "box_style": style, "ply": str(len(layers)), "length_mm": l, "width_mm": w, "height_mm": h, "deckle_mm": deckle, "production_line": line,
			"joint_type": joint, "print_colours": colours, "quantity": QTY if not out else 1000, "freight_cost": 0.9 if not out else 0, "required_bs": 10 if not out else 0,
		})
		for position, item, flute in layers:
			doc.append("layers", {"position": position, "paper_item": item, "flute": flute})
		post(doc)
		out[name] = {"spec": doc.name, **doc.make_item_and_bom()}
	return out


def opening_stock(s):
	sr = stamp(frappe.new_doc("Stock Reconciliation"), "2026-12-01", "08:00:00")
	sr.update({"purpose": "Opening Stock", "company": COMPANY, "expense_account": frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Temporary"}), "cost_center": W("Main")})
	batch = frappe.get_doc({
		"doctype": "Batch", "item": paper("Kraft", 120, 18, 1300), "batch_id": "REEL-OPEN-0001", "manufacturing_date": "2026-11-20", "corr_inward_date": "2026-11-20", "corr_supplier_reel_no": "OLD-7781",
		"corr_inward_weight": 480, "corr_gsm": 120, "corr_bf": 18, "corr_deckle_mm": 1300, "corr_location": "A-01", "corr_quality_status": "Released",
	}).insert()
	sr.append("items", {"item_code": batch.item, "warehouse": W("Reel Store"), "qty": 480, "valuation_rate": 32.5, "batch_no": batch.name, "use_serial_batch_fields": 1})
	return {"opening": post(sr), "reel": batch.name}


# ---- 2. enquiry to order ----
def enquiry_to_order(s):
	from erpnext.crm.doctype.opportunity.opportunity import make_quotation as _mq  # noqa: F401  standard path also available
	from erpnext.selling.doctype.quotation.quotation import make_sales_order

	spec = s.specifications["Biscuit Carton 5 Ply"]["spec"]
	lead = add("Lead", filters={"company_name": "Demo Foods Enquiry"}, first_name="Demo", last_name="Buyer", company_name="Demo Foods Enquiry", company=COMPANY, status="Open")
	opp = frappe.get_doc({"doctype": "Opportunity", "opportunity_from": "Customer", "party_name": CUSTOMER, "company": COMPANY, "transaction_date": "2026-12-01", "expected_closing": "2026-12-05", "probability": 70, "currency": "INR", "conversion_rate": 1}).insert()
	frappe.db.set_value("Box Specification", spec, "opportunity", opp.name)
	sample = frappe.get_doc({
		"doctype": "Sample Request", "customer": CUSTOMER, "box_specification": spec, "sample_qty": 3, "request_date": "2026-12-01", "status": "Approved", "dispatch_date": "2026-12-02",
		"feedback_date": "2026-12-03", "customer_feedback": "Fit and print approved",
	}).insert()
	q = stamp(make_quotation(spec), "2026-12-03")
	q.valid_till = "2026-12-31"
	q.opportunity = opp.name
	gst(q, "Sales")
	post(q)
	so = stamp(make_sales_order(q.name), "2026-12-03")
	so.delivery_date = "2026-12-22"
	so.po_no, so.po_date = "DEMO-PO-1001", "2026-12-03"
	for r in so.items:
		r.delivery_date = "2026-12-22"
	post(so)
	return {"lead": lead, "opportunity": opp.name, "sample": sample.name, "quotation": q.name, "sales_order": so.name}


# ---- 3. plan, buy ----
def plan_and_purchase(s):
	from erpnext.buying.doctype.request_for_quotation.request_for_quotation import make_supplier_quotation_from_rfq
	from erpnext.buying.doctype.supplier_quotation.supplier_quotation import make_purchase_order
	from erpnext.manufacturing.doctype.production_plan.production_plan import get_items_for_material_requests
	from erpnext.stock.doctype.material_request.material_request import make_purchase_order as po_from_mr
	from erpnext.stock.doctype.material_request.material_request import make_request_for_quotation

	so = frappe.get_doc("Sales Order", s.enquiry_to_order["sales_order"])
	pp = stamp(frappe.new_doc("Production Plan"), "2026-12-03")
	pp.update({"company": COMPANY, "get_items_from": "Sales Order", "for_warehouse": W("Reel Store")})
	pp.append("sales_orders", {"sales_order": so.name, "sales_order_date": so.transaction_date, "customer": so.customer, "grand_total": so.grand_total})
	pp.get_items()
	for r in pp.po_items:
		r.warehouse = W("Box Godown")
		r.planned_start_date = "2026-12-10 08:00:00"
	pp.insert()
	needs = get_items_for_material_requests(pp.as_dict())
	for r in needs:
		if r["item_code"] == "GLUE-CORR":
			continue  # made in the glue kitchen
		r["schedule_date"] = frappe.utils.nowdate()  # the standard action dates the request today
		r["warehouse"] = frappe.db.get_value("Item Default", {"parent": r["item_code"], "company": COMPANY}, "default_warehouse")
		# reels and drums are bought whole, so the planner rounds up here
		r["quantity"] = math.ceil(r["quantity"] / 100) * 100 + 100 if r["item_code"].startswith("PAPER") else math.ceil(r["quantity"]) + 2
		pp.append("mr_items", r)
	pp.save()
	pp.submit()
	pp.make_material_request()
	mrs = frappe.get_all("Material Request Item", {"production_plan": pp.name}, pluck="parent", distinct=True)
	for name in mrs:
		if frappe.db.get_value("Material Request", name, "docstatus") == 0:
			mr = stamp(frappe.get_doc("Material Request", name), "2026-12-03")
			for r in [mr, *mr.items]:
				r.schedule_date = "2026-12-08"
			mr.submit()

	reels = [r for r in frappe.get_all("Material Request Item", {"parent": ["in", mrs]}, ["parent", "item_code", "name", "qty"]) if r.item_code.startswith("PAPER")]
	rfq = stamp(make_request_for_quotation(reels[0].parent), "2026-12-04")
	rfq.items = [r for r in rfq.items if r.item_code.startswith("PAPER")]
	for r in rfq.items:
		r.schedule_date = "2026-12-08"
	for supplier in ("Demo Kraft Mills", "Demo Paper Traders"):
		rfq.append("suppliers", {"supplier": supplier, "send_email": 0})
	rfq.message_for_supplier = "Please quote for the reels below."
	post(rfq)
	quotes = {}
	for supplier, extra in (("Demo Kraft Mills", 0), ("Demo Paper Traders", 1.25)):
		sq = stamp(make_supplier_quotation_from_rfq(rfq.name, for_supplier=supplier), "2026-12-05")
		sq.valid_till = "2026-12-31"
		for r in sq.items:
			r.rate = flt(frappe.db.get_value("Item", r.item_code, "standard_rate")) + 0.5 + extra
		gst(sq, "Purchase")
		quotes[supplier] = post(sq)
	po = stamp(make_purchase_order(quotes["Demo Kraft Mills"]), "2026-12-05")
	po.schedule_date = "2026-12-08"
	for r in po.items:
		r.schedule_date = "2026-12-08"
	post(po)

	consumables = stamp(po_from_mr(reels[0].parent), "2026-12-05")
	consumables.supplier = "Demo Chemicals"
	consumables.items = [r for r in consumables.items if not r.item_code.startswith("PAPER")]
	for item, qty in (("CHEM-STARCH", 100), ("CHEM-CAUSTIC", 5), ("CHEM-BORAX", 5)):
		consumables.append("items", {"item_code": item, "qty": qty, "warehouse": W("Chemical and Consumable Store")})
	consumables.schedule_date = "2026-12-08"
	consumables.run_method("set_missing_values")
	for r in consumables.items:
		r.schedule_date = "2026-12-08"
		r.rate = frappe.db.get_value("Item", r.item_code, "standard_rate")
	gst(consumables, "Purchase")
	post(consumables)
	pp.reload()
	pp.make_work_order()
	wo = frappe.db.get_value("Work Order", {"production_plan": pp.name})
	return {"production_plan": pp.name, "material_requests": mrs, "rfq": rfq.name, "supplier_quotations": quotes, "purchase_order": po.name, "consumables_po": consumables.name, "work_order": wo}


# ---- 4. reels in ----
def receive_reels(s):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	p = s.plan_and_purchase
	out = {"receipts": [], "gate": [], "inspections": 0}
	remaining = {r.name: r.qty for r in frappe.get_doc("Purchase Order", p["purchase_order"]).items}
	for n, date in enumerate(("2026-12-07", "2026-12-09")):
		pr = stamp(make_purchase_receipt(p["purchase_order"]), date)
		pr.supplier_delivery_note = f"DKM-{501 + n}"
		rows, pr.items = pr.items, []
		serial = 0
		for r in rows:
			# half of each paper comes on each truck, in reels of up to 650 Kg
			total = remaining[r.purchase_order_item] / 2
			reels = math.ceil(total / 650)
			for i in range(reels):
				serial += 1
				qty = flt(total / reels - (3 + i), 0)
				row = r.as_dict()
				for f in ("name", "idx", "batch_no"):
					row.pop(f, None)
				row.update({"qty": qty, "received_qty": qty, "stock_qty": qty, "received_stock_qty": qty, "corr_supplier_reel_no": f"DKM/{n + 1}/{serial:03d}", "corr_location": f"{'BC'[n]}-{serial:02d}", "__islocal": 1})
				pr.append("items", row)
		pr.insert()
		for r in pr.items:
			qi = inspect(pr, r, "Incoming", [1.2, 2.0, 7.1, 32])
			frappe.db.set_value("Purchase Receipt Item", r.name, "quality_inspection", qi)
			out["inspections"] += 1
		pr.reload()
		pr.submit()
		out["receipts"].append(pr.name)
		weight = sum(r.qty for r in pr.items)
		out["gate"].append(gate("Inward", "Purchase Receipt", pr, date, "GJ15XX0011", weight))
	pr = stamp(make_purchase_receipt(p["consumables_po"]), "2026-12-08")
	pr.supplier_delivery_note = "DC-88"
	out["consumables_receipt"] = post(pr)

	# inward freight becomes part of each reel's cost layer
	lcv = stamp(frappe.new_doc("Landed Cost Voucher"), "2026-12-07")
	first = frappe.get_doc("Purchase Receipt", out["receipts"][0])
	lcv.update({"company": COMPANY, "distribute_charges_based_on": "Qty"})
	lcv.append("purchase_receipts", {"receipt_document_type": "Purchase Receipt", "receipt_document": first.name, "supplier": first.supplier, "grand_total": first.grand_total, "posting_date": first.posting_date})
	lcv.get_items_from_purchase_receipts()
	lcv.append("taxes", {"description": "Inward freight", "expense_account": W("Inward Freight Absorbed"), "amount": 2400})
	out["landed_cost"] = post(lcv)
	return out


def inspect(doc, row, kind, readings, date=None):
	template = frappe.db.get_value("Item", row.item_code, "quality_inspection_template")
	qi = frappe.new_doc("Quality Inspection")
	qi.update({
		"inspection_type": kind, "reference_type": doc.doctype, "reference_name": doc.name, "item_code": row.item_code, "sample_size": 1, "inspected_by": "Administrator", "report_date": date or doc.posting_date,
		"quality_inspection_template": template, "company": COMPANY, "child_row_reference": row.name,
	})
	qi.get_quality_inspection_template()
	for reading, value in zip(qi.readings, readings, strict=True):
		reading.reading_1 = str(value)
	return post(qi)


def gate(direction, purpose, doc, date, vehicle, weight=0, driver="Demo Driver"):
	g = frappe.new_doc("Vehicle Gate Entry")
	g.update({
		"direction": direction, "company": COMPANY, "vehicle_no": vehicle, "driver_name": driver, "purpose": purpose, "in_time": f"{date} 09:00:00", "out_time": f"{date} 11:10:00", "reference_doctype": doc.doctype, "reference_name": doc.name,
		"challan_no": doc.get("supplier_delivery_note") or doc.name, "declared_qty": weight, "verified_qty": weight, "tare_weight": 5200, "gross_weight": 5200 + flt(weight),
	})
	return post(g)


def supplier_bills(s):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
	from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice

	out = {"invoices": []}
	for i, pr in enumerate([*s.receive_reels["receipts"], s.receive_reels["consumables_receipt"]]):
		pi = stamp(make_purchase_invoice(pr), "2026-12-10")
		pi.bill_no, pi.bill_date = f"DEMO-BILL-{i + 1}", "2026-12-09"
		pi.due_date = "2027-01-09"
		out["invoices"].append(post(pi))
	pe = stamp(get_payment_entry("Purchase Invoice", out["invoices"][0], bank_account=W("HDFC Bank Current")), "2026-12-24")
	pe.reference_no, pe.reference_date, pe.mode_of_payment = "NEFT-DEMO-1", "2026-12-24", "NEFT"
	out["payment"] = post(pe)
	return out


# ---- 5. make ----
def glue_kitchen(s):
	formula = frappe.db.get_value("Glue Formulation", {"formulation_name": "Stein-Hall Standard", "docstatus": 1, "is_active": 1})
	gb = frappe.new_doc("Glue Batch")
	gb.update({
		"formulation": formula, "company": COMPANY, "posting_date": "2026-12-10", "planned_qty": 260, "actual_qty": 256, "prep_minutes": 50, "work_order": s.plan_and_purchase["work_order"], "production_line": "Automated",
		"source_warehouse": W("Chemical and Consumable Store"), "target_warehouse": W("Glue Kitchen"), "viscosity": 34, "gel_temp": 61, "solids": 23.5,
	})
	return {"glue_batch": post(gb), "stock_entry": gb.stock_entry}


def issue_material(s):
	from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry

	from corrugation_erp.utils import stock_batches

	wo = frappe.get_doc("Work Order", s.plan_and_purchase["work_order"])
	wo.update({"wip_warehouse": W("Production WIP"), "fg_warehouse": W("Box Godown"), "scrap_warehouse": W("Scrap Yard"), "planned_start_date": "2026-12-11 08:00:00"})
	for r in wo.required_items:
		r.source_warehouse = frappe.db.get_value("Item Default", {"parent": r.item_code, "company": COMPANY}, "default_warehouse")
	wo.save()
	wo.submit()
	se = stamp(frappe.get_doc(make_stock_entry(wo.name, "Material Transfer for Manufacture", wo.qty)), "2026-12-11", "07:30:00")
	rows, se.items = se.items, []
	first_paper = paper("Kraft", 120, 18, 1300)
	oldest = stock_batches(first_paper, W("Reel Store"))
	for r in rows:
		row = r.as_dict()
		for f in ("name", "idx"):
			row.pop(f, None)
		if not r.item_code.startswith("PAPER"):
			se.append("items", row)
			continue
		need = flt(r.qty)
		batches = stock_batches(r.item_code, W("Reel Store"))
		if r.item_code == first_paper:
			batches = [*batches[1:], batches[0]]  # deliberately skips the oldest reel to show the FIFO control
		for b in batches:
			take = min(need, b.qty)
			if take <= 0.001:
				break
			se.append("items", {**row, "qty": flt(take, 3), "transfer_qty": flt(take, 3), "batch_no": b.batch_no, "use_serial_batch_fields": 1, "serial_and_batch_bundle": None})
			need -= take
	se.insert()
	blocked = None
	frappe.db.savepoint("fifo")
	try:
		se.submit()
	except frappe.ValidationError as e:
		blocked = str(e)
		frappe.db.rollback(save_point="fifo")
	if not blocked:
		frappe.throw("FIFO control did not stop the out-of-sequence issue")
	exceptions = frappe.get_all("FIFO Exception", {"voucher_no": se.name}, pluck="name")
	for name in exceptions:
		frappe.get_doc("FIFO Exception", name).decide("Approved", "Oldest Reel Not Accessible", f"{oldest[0].batch_no} is behind stacked reels, will be used on the next job")
	se = frappe.get_doc("Stock Entry", se.name)
	se.submit()
	return {"issue": se.name, "fifo_blocked": blocked, "fifo_exceptions": exceptions}


def production(s):
	wo = s.plan_and_purchase["work_order"]
	cards = frappe.get_all("Job Card", {"work_order": wo, "docstatus": 0}, ["name", "operation", "workstation"], order_by="sequence_id, name")
	spec = s.specifications["Biscuit Carton 5 Ply"]["spec"]
	plate = add("Plate and Die", "PLT-0001", tool_id="PLT-0001", tool_type="Printing Plate", customer=CUSTOMER, box_specification=spec, colour="Red + Blue", storage_location="Rack P-3", life_impressions=200000, next_maintenance_at=50000)
	out = {"job_cards": [], "plate": plate, "machine_log": []}
	times = [("08:00:00", "09:10:00"), ("09:30:00", "11:00:00"), ("11:15:00", "12:40:00"), ("13:30:00", "14:30:00"), ("14:30:00", "15:20:00")]
	for i, jc in enumerate(cards):
		start, end = (f"2026-12-11 {t}" for t in times[i])
		if i == 0:
			message = machine.send_job(jc.name)
			machine.acknowledge(message)
			data = {"from_time": start, "to_time": end, "good_qty": QTY, "speed_mpm": 95, "length_m": 3600, "downtime_min": 8}
			first = machine.receive("DEMO-CORR-0001", jc.workstation, jc.name, data)
			again = machine.receive("DEMO-CORR-0001", jc.workstation, jc.name, data)
			bad = machine.receive("DEMO-CORR-0002", jc.workstation, "UNKNOWN-JOB", data)
			if first["status"] != "Processed" or not again["duplicate"] or bad["status"] != "Failed":
				frappe.throw(f"Machine interface check failed: {first} {again} {bad}")
			out["machine_log"] = [message, "DEMO-CORR-0001", "DEMO-CORR-0002"]
		doc = frappe.get_doc("Job Card", jc.name)
		doc.posting_date = "2026-12-11"
		if i:
			doc.append("time_logs", {"from_time": start, "to_time": end, "completed_qty": QTY})
		if jc.operation == "Flexo Print and Slot":
			doc.corr_tool = plate
		doc.save()
		doc.submit()
		out["job_cards"].append(f"{jc.name}: {jc.operation}")
	paper_in = frappe.db.sql("select sum(d.transfer_qty) from `tabStock Entry Detail` d where d.parent = %s and d.item_code like 'PAPER%%'", s.issue_material["issue"])[0][0]
	out["wastage"] = []
	for i, (share, reason, scrap) in enumerate(((0.062, "Deckle Trim", "SCRAP-TRIM"), (0.018, "Print Setup", "SCRAP-PRINTED"), (0.004, "Handling Damage", "SCRAP-MIXED"))):
		w = frappe.new_doc("Production Wastage")
		w.update({"work_order": wo, "job_card": cards[i].name, "operation": cards[i].operation, "workstation": cards[i].workstation, "company": COMPANY, "posting_date": "2026-12-11", "input_kg": flt(paper_in, 1), "target_warehouse": W("Scrap Yard")})
		w.append("items", {"scrap_item": scrap, "weight_kg": flt(paper_in * share, 1), "reason": reason})
		if i == 0:
			w.append("items", {"scrap_item": "SCRAP-CORE", "weight_kg": 14, "reason": "Core"})
		out["wastage"].append(post(w))
		if w.above_target:
			w.reload()
			w.update({"root_cause": "2-up layout leaves 80 mm trim on a 1300 mm deckle", "corrective_action": "Combine with a 100 mm partition strip or buy a 1250 mm deckle", "closure_status": "Closed"})
			w.save()
	return out


def finish(s):
	"""Book boxes at the cost of the reels consumed, then return the part reel (standard Return Components)."""
	from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry, make_stock_return_entry

	wo = s.plan_and_purchase["work_order"]
	se = stamp(frappe.get_doc(make_stock_entry(wo, "Manufacture", QTY)), "2026-12-11", "16:00:00")
	part_reel = next(r for r in reversed(se.items) if r.item_code.startswith("PAPER"))
	part_reel.qty = flt(part_reel.qty - 22, 3)  # weighed: 22 Kg left on the last reel
	part_reel.transfer_qty = part_reel.qty
	se.insert()
	fg = next(r for r in se.items if r.is_finished_item)
	qi = inspect(se, fg, "In Process", [11.6, 420, 7.4, 1])
	frappe.db.set_value("Stock Entry Detail", fg.name, "quality_inspection", qi)
	se.reload()
	se.submit()
	ret = stamp(make_stock_return_entry(wo), "2026-12-11", "17:00:00")
	ret.company = COMPANY
	for r in ret.items:  # the standard action uses the site's default company
		r.cost_center = W("Main")
		r.expense_account = frappe.db.get_value("Company", COMPANY, "stock_adjustment_account")
	post(ret)
	fg = next(r for r in se.items if r.is_finished_item)
	bundle = frappe.db.get_value("Stock Entry Detail", fg.name, "serial_and_batch_bundle")
	batch = frappe.db.get_value("Serial and Batch Entry", {"parent": bundle}, "batch_no")
	return {"reel_return": ret.name, "manufacture": se.name, "inspection": qi, "box_batch": batch, "cost_per_box": flt(fg.valuation_rate, 4), "work_order_status": frappe.db.get_value("Work Order", wo, "status")}


def scrap_to_sale(s):
	stock = {r.item_code: flt(r.actual_qty) for r in frappe.get_all("Bin", {"warehouse": W("Scrap Yard"), "actual_qty": [">", 0]}, ["item_code", "actual_qty"])}
	bale = frappe.new_doc("Scrap Bale")
	bale.update({"company": COMPANY, "posting_date": "2026-12-12", "bale_item": "BALE-PAPER", "source_warehouse": W("Scrap Yard"), "target_warehouse": W("Bale Store"), "storage_location": "Yard 2", "tare_weight": 4, "gross_weight": sum(stock.values()) + 4})
	for item, qty in stock.items():
		bale.append("items", {"scrap_item": item, "weight_kg": qty})
	post(bale)
	si = stamp(frappe.new_doc("Sales Invoice"), "2026-12-14")
	si.update({"customer": "Demo Waste Paper Traders", "company": COMPANY, "update_stock": 1, "due_date": "2026-12-14"})
	si.append("items", {"item_code": "BALE-PAPER", "qty": bale.net_weight, "rate": 15.5, "warehouse": W("Bale Store"), "batch_no": bale.batch_no, "use_serial_batch_fields": 1, "income_account": W("Scrap Sales")})
	si.run_method("set_missing_values")
	si.items[0].rate = 15.5
	gst(si, "Sales")
	post(si)
	return {"bale": bale.name, "net_kg": bale.net_weight, "sale": si.name, "gate_pass": gate("Outward", "Scrap Sale", si, "2026-12-14", "GJ01XX0099", bale.net_weight)}


# ---- 6. dispatch ----
def dispatch(s):
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

	so = s.enquiry_to_order["sales_order"]
	address = frappe.db.get_value("Dynamic Link", {"link_doctype": "Customer", "link_name": CUSTOMER, "parenttype": "Address"}, "parent")
	out = {"delivery_notes": [], "trips": [], "gate": []}
	plans = [
		("2026-12-15", 3000, "We Bear - Included in Price", "GJ01XX0001", "Demo Driver (Own)"),
		("2026-12-18", 2000, "We Pay and Recover", "GJ01XX0002", "Demo Driver (Hired)"),
	]
	for date, qty, term, vehicle, driver in plans:
		dn = stamp(make_delivery_note(so), date)
		dn.corr_freight_term = term
		dn.items[0].update({"qty": qty, "batch_no": s.finish["box_batch"], "use_serial_batch_fields": 1})
		dn.vehicle_no = vehicle
		post(dn)
		own = vehicle.endswith("1")
		trip = frappe.new_doc("Delivery Trip")
		trip.update({
			"company": COMPANY, "vehicle": vehicle, "driver": frappe.db.get_value("Driver", {"full_name": driver}), "driver_name": driver, "departure_time": f"{date} 12:00:00", "corr_route": "Ahmedabad - Vadodara",
			"corr_start_odometer": 48200 if own else 0, "corr_lr_no": None if own else "LR-DEMO-7001",
		})
		trip.append("delivery_stops", {"customer": CUSTOMER, "address": address, "delivery_note": dn.name, "corr_pod_status": "Pending"})
		post(trip)
		out["gate"].append(gate("Outward", "Sales Dispatch", trip, date, vehicle, trip.corr_total_weight, driver))
		trip.reload()
		if own:
			trip.update({"corr_end_odometer": 48432, "corr_fuel_litres": 46, "corr_fuel_cost": 4232, "corr_toll": 310, "corr_driver_expense": 700})
		trip.delivery_stops[0].update({"corr_pod_status": "Delivered", "corr_received_by": "Store In-charge", "corr_delivered_on": f"{date} 16:30:00"})
		trip.save()
		out["delivery_notes"].append(dn.name)
		out["trips"].append(trip.name)
	from corrugation_erp.trip import make_transporter_bill

	pi = stamp(make_transporter_bill(out["trips"][1]), "2026-12-20")
	out["transporter_bill"] = post(pi)
	return out


# ---- 7. invoice, collect ----
def invoice_and_collect(s):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
	from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

	from corrugation_erp.trip import add_freight_recovery

	out = {"invoices": []}
	for i, (dn, date) in enumerate(zip(s.dispatch["delivery_notes"], ("2026-12-15", "2026-12-19"), strict=True)):
		si = stamp(make_sales_invoice(dn), date)
		si.due_date = "2027-01-18"
		si.payment_schedule = []
		si.insert()
		if i == 1:
			out["freight_recovered"] = add_freight_recovery(si.name)
			si.reload()
		si.submit()
		out["invoices"].append(si.name)
	first = frappe.get_doc("Sales Invoice", out["invoices"][0])
	pdc = frappe.new_doc("Post Dated Cheque")
	pdc.update({
		"direction": "Received", "company": COMPANY, "party_type": "Customer", "party": CUSTOMER, "amount": first.outstanding_amount, "cheque_no": "004512", "drawn_on": "Sample Bank", "received_date": "2026-12-16", "cheque_date": "2026-12-22",
		"reference_doctype": "Sales Invoice", "reference_name": first.name, "bank_account": W("HDFC Bank Current"),
	})
	post(pdc)
	pdc.deposit("2026-12-22")
	pdc.reload()
	out["cheque"], out["cheque_receipt"] = pdc.name, pdc.realise("2026-12-24")
	pe = stamp(get_payment_entry("Sales Invoice", out["invoices"][1], bank_account=W("HDFC Bank Current")), "2026-12-24")
	pe.reference_no, pe.reference_date, pe.mode_of_payment = "NEFT-DEMO-2", "2026-12-24", "NEFT"
	pe.paid_amount = pe.received_amount = 20000
	pe.references[0].allocated_amount = 20000
	out["part_payment"] = post(pe)
	clearance = frappe.new_doc("Bank Clearance")
	clearance.update({"account": W("HDFC Bank Current"), "account_currency": "INR", "from_date": "2026-12-01", "to_date": "2026-12-26", "include_reconciled_entries": 0})
	clearance.get_payment_entries()
	for r in clearance.payment_entries:
		r.clearance_date = "2026-12-24"
	clearance.update_clearance_date()
	return out


# ---- 8. complaint ----
def complaint(s):
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return as credit_note
	from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_return

	dn = s.dispatch["delivery_notes"][1]
	issue = frappe.get_doc({
		"doctype": "Issue", "subject": "20 boxes with open glue flap", "customer": CUSTOMER, "company": COMPANY, "raised_by": "buyer@example.com", "opening_date": "2026-12-21", "priority": "High" if frappe.db.exists("Issue Priority", "High") else None,
		"corr_sales_order": s.enquiry_to_order["sales_order"], "corr_delivery_note": dn, "corr_batch_no": s.finish["box_batch"], "corr_defect_category": "Pasting / Delamination", "corr_defect_qty": 20,
	}).insert()
	ret = stamp(make_sales_return(dn), "2026-12-22")
	ret.items[0].update({"qty": -20, "warehouse": W("Rejected Stock"), "batch_no": s.finish["box_batch"], "use_serial_batch_fields": 1, "serial_and_batch_bundle": None})
	ret.items = ret.items[:1]
	post(ret)
	cn = stamp(credit_note(s.invoice_and_collect["invoices"][1]), "2026-12-23")
	cn.items = [r for r in cn.items if r.item_code != "SRV-FREIGHT"]
	cn.items[0].qty = -20
	cn.payment_schedule = []
	cn.update_outstanding_for_self = 0
	post(cn)
	issue.update({"corr_credit_note": cn.name, "corr_root_cause": "Low glue application at folder gluer after a nozzle block", "corr_corrective_action": "Nozzle check added at every job start", "status": "Closed"})
	issue.save()
	return {"issue": issue.name, "return": ret.name, "credit_note": cn.name}


# ---- 9. better layouts, issued as controlled design revisions ----
def design_revision(s):
	out = {}
	for name, kind, deckle in (("E-commerce Mailer", None, 1300), ("Motor Carton Full Overlap", None, 1100)):
		old = frappe.get_doc("Box Specification", s.specifications[name]["spec"])
		old.cancel()
		new = frappe.copy_doc(old)
		new.amended_from = old.name
		new.deckle_mm = deckle
		for d in new.layers:
			d.paper_item = d.paper_item.replace(f"-{int(old.deckle_mm)}MM", f"-{deckle}MM")
		post(new)
		out[name] = {"old": old.name, "new": new.name, "trim_before": old.trim_percent, "trim_after": new.trim_percent, **new.make_item_and_bom()}
	for bom in frappe.get_all("BOM", {"company": COMPANY, "docstatus": 1, "is_active": 1}, pluck="name"):
		frappe.get_doc("BOM", bom).update_cost(update_parent=False, from_child_bom=False, update_hour_rate=False)
	return out


# ---- 10. attendance to payroll (November) ----
def payroll(s):
	accounts = {}
	for name, parent in (("PF Payable", "Duties and Taxes"), ("ESI Payable", "Duties and Taxes"), ("Professional Tax Payable", "Duties and Taxes"), ("Wages and Salaries", "Direct Expenses")):
		group = frappe.db.get_value("Account", {"company": COMPANY, "account_name": parent, "is_group": 1})
		accounts[name] = add("Account", filters={"account_name": name, "company": COMPANY}, account_name=name, company=COMPANY, parent_account=group)
	frappe.db.set_value("Account", W("Payroll Payable"), "account_type", "Payable")
	holidays = "Sakshi Holidays 2026-27"
	if not frappe.db.exists("Holiday List", holidays):
		h = frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": holidays, "from_date": "2026-04-01", "to_date": "2027-03-31", "weekly_off": "Sunday"})
		h.get_weekly_off_dates()
		h.insert()
	if not frappe.db.exists("Holiday List Assignment", {"assigned_to": COMPANY, "docstatus": 1}):
		post(frappe.get_doc({"doctype": "Holiday List Assignment", "applicable_for": "Company", "assigned_to": COMPANY, "holiday_list": holidays, "from_date": "2026-04-01"}))
	shift = add("Shift Type", "SP General Shift", filters={"name": "SP General Shift"}, __newname="SP General Shift", start_time="08:00:00", end_time="17:00:00", holiday_list=holidays)
	for comp, abbr, kind, account in (
		("Basic", "B", "Earning", "Wages and Salaries"), ("House Rent Allowance", "HRA", "Earning", "Wages and Salaries"), ("Overtime", "OT", "Earning", "Wages and Salaries"),
		("PF Employee Share", "PFE", "Deduction", "PF Payable"), ("ESI Employee Share", "ESI", "Deduction", "ESI Payable"), ("Professional Tax", "PT", "Deduction", "Professional Tax Payable"),
	):
		add("Salary Component", filters={"name": comp}, salary_component=comp, salary_component_abbr=abbr, type=kind, depends_on_payment_days=1 if kind == "Earning" and comp != "Overtime" else 0)
		c = frappe.get_doc("Salary Component", comp)
		if not any(a.company == COMPANY for a in c.accounts):
			c.append("accounts", {"company": COMPANY, "account": accounts[account]})
			c.save()
	structure = "Sakshi Factory Staff"
	if not frappe.db.exists("Salary Structure", structure):
		ss = frappe.new_doc("Salary Structure")
		ss.update({"__newname": structure, "name": structure, "company": COMPANY, "is_active": "Yes", "payroll_frequency": "Monthly", "currency": "INR"})
		abbr = lambda c: frappe.db.get_value("Salary Component", c, "salary_component_abbr")
		b, hra = abbr("Basic"), abbr("House Rent Allowance")
		ss.append("earnings", {"salary_component": "Basic", "abbr": b, "amount_based_on_formula": 1, "formula": "base * 0.7", "depends_on_payment_days": 1})
		ss.append("earnings", {"salary_component": "House Rent Allowance", "abbr": hra, "amount_based_on_formula": 1, "formula": "base * 0.3", "depends_on_payment_days": 1})
		ss.append("deductions", {"salary_component": "PF Employee Share", "abbr": abbr("PF Employee Share"), "amount_based_on_formula": 1, "formula": f"({b} if {b} < 15000 else 15000) * 0.12"})
		ss.append("deductions", {"salary_component": "ESI Employee Share", "abbr": abbr("ESI Employee Share"), "amount_based_on_formula": 1, "condition": "base <= 21000", "formula": "gross_pay * 0.0075"})
		ss.append("deductions", {"salary_component": "Professional Tax", "abbr": abbr("Professional Tax"), "amount": 200, "condition": "gross_pay > 12000"})
		ss.insert()
		ss.submit()
	staff = []
	for first, designation, dept, base in (("Demo Operator", "Machine Operator", "Production", 18000), ("Demo Inspector", "Quality Inspector", "Quality Management", 20000), ("Demo Dispatcher", "Dispatch Assistant", "Dispatch", 16000)):
		add("Designation", designation, designation_name=designation)
		emp = add("Employee", filters={"first_name": first, "company": COMPANY}, first_name=first, company=COMPANY, gender="Other", date_of_birth="1995-01-01", date_of_joining="2026-04-01", status="Active",
			designation=designation, department=W(dept), holiday_list=holidays, default_shift=shift)
		staff.append(emp)
		if not frappe.db.exists("Salary Structure Assignment", {"employee": emp, "docstatus": 1}):
			post(frappe.get_doc({"doctype": "Salary Structure Assignment", "employee": emp, "salary_structure": structure, "company": COMPANY, "from_date": "2026-04-01", "base": base, "currency": "INR", "payroll_payable_account": W("Payroll Payable")}))
	# leave
	post(frappe.get_doc({"doctype": "Leave Allocation", "employee": staff[0], "leave_type": "Casual Leave", "from_date": "2026-04-01", "to_date": "2027-03-31", "new_leaves_allocated": 8}))
	leave = frappe.get_doc({"doctype": "Leave Application", "employee": staff[0], "leave_type": "Casual Leave", "from_date": "2026-11-12", "to_date": "2026-11-12", "posting_date": "2026-11-10", "status": "Approved", "leave_approver": "Administrator", "company": COMPANY})
	leave.flags.ignore_permissions = True
	post(leave)
	off = {getdate(d) for d in frappe.get_all("Holiday", {"parent": holidays}, pluck="holiday_date")}
	for emp in staff:
		for day in range(1, 31):
			date = getdate(f"2026-11-{day:02d}")
			if date in off or (emp == staff[0] and day == 12):
				continue
			status = "Absent" if emp == staff[2] and day == 18 else "Present"
			post(frappe.get_doc({"doctype": "Attendance", "employee": emp, "attendance_date": date, "status": status, "shift": shift, "company": COMPANY}))
	extra = post(frappe.get_doc({"doctype": "Additional Salary", "employee": staff[0], "company": COMPANY, "salary_component": "Overtime", "amount": 1100, "payroll_date": "2026-11-30", "currency": "INR", "overwrite_salary_structure_amount": 0}))
	pe = frappe.get_doc({
		"doctype": "Payroll Entry", "company": COMPANY, "posting_date": "2026-11-30", "payroll_frequency": "Monthly", "salary_slip_based_on_timesheet": 0, "start_date": "2026-11-01", "end_date": "2026-11-30", "currency": "INR", "exchange_rate": 1,
		"payroll_payable_account": W("Payroll Payable"), "cost_center": W("Main"), "payment_account": W("HDFC Bank Current"),
	})
	pe.fill_employee_details()
	pe.insert()
	pe.submit()
	pe.reload()
	if not frappe.db.count("Salary Slip", {"payroll_entry": pe.name}):
		pe.create_salary_slips()
		pe.reload()
	pe.submit_salary_slips()
	pe.reload()
	slips = frappe.get_all("Salary Slip", {"payroll_entry": pe.name}, ["name", "employee_name", "payment_days", "gross_pay", "total_deduction", "net_pay", "docstatus", "journal_entry"])
	return {"employees": staff, "leave": leave.name, "overtime": extra, "payroll_entry": pe.name, "slips": slips}
