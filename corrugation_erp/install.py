import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

FREIGHT = "\nWe Bear - Included in Price\nWe Bear - Billed Separately\nCustomer Arranges Vehicle\nCustomer Pays Transporter (To-Pay)\nWe Pay and Recover"
VEHICLES = "\nTempo\nLCV\nTruck 14 ft\nTruck 19 ft\nTruck 32 ft"


def f(name, label, fieldtype, after, **kw):
	return {"fieldname": f"corr_{name}", "label": label, "fieldtype": fieldtype, "insert_after": after, "module": "Corrugation", **kw}


def chain(after, *rows):
	out = []
	for name, label, fieldtype, *rest in rows:
		out.append(f(name, label, fieldtype, after, **(rest[0] if rest else {})))
		after = f"corr_{name}"
	return out


SPEC = {"options": "Box Specification"}
RO = {"read_only": 1, "no_copy": 1}
SUB = {"allow_on_submit": 1, "no_copy": 1}
OWN = {"depends_on": "eval:doc.corr_ownership=='Own'"}
HIRED = {"depends_on": "eval:doc.corr_ownership=='Hired'"}


def custom_fields():
	freight = lambda after, **kw: [f("freight_term", "Freight Term", "Select", after, options=FREIGHT, **kw)]
	return {
		"Item": chain(
			"stock_uom", ("sec_paper", "Paper and Box", "Section Break", {"collapsible": 1}), ("gsm", "GSM", "Float"), ("bf", "BF", "Float"),
			("col_paper", "", "Column Break"), ("deckle_mm", "Deckle (mm)", "Float"), ("paper_grade", "Paper Grade", "Data"),
			("box_specification", "Box Specification", "Link", {**SPEC, "read_only": 1}),
		),
		"Batch": chain(
			"item_name", ("sec_reel", "Reel", "Section Break"), ("inward_date", "Inward Date (FIFO)", "Date", {"in_list_view": 1}),
			("supplier_reel_no", "Supplier Reel No", "Data", {"in_standard_filter": 1}), ("inward_weight", "Inward Weight (Kg)", "Float"), ("location", "Rack / Bay", "Data", {"in_list_view": 1}),
			("col_reel", "", "Column Break"), ("gsm", "GSM", "Float"), ("bf", "BF", "Float"), ("deckle_mm", "Deckle (mm)", "Float"),
			("quality_status", "Quality Status", "Select", {"options": "\nReleased\nHold\nRejected", "in_list_view": 1}),
			("reserved_sales_order", "Reserved for Sales Order", "Link", {"options": "Sales Order"}),
		),
		"Purchase Receipt Item": chain("item_name", ("supplier_reel_no", "Supplier Reel No", "Data", {"in_list_view": 1}), ("location", "Rack / Bay", "Data")),
		"Quotation Item": [f("box_specification", "Box Specification", "Link", "item_name", **SPEC)],
		"Sales Order Item": [f("box_specification", "Box Specification", "Link", "item_name", **SPEC)],
		"Customer": freight("customer_group"),
		"Sales Order": freight("delivery_date"),
		"Delivery Note": [
			*freight("set_posting_time"),
			*chain("corr_freight_term", ("allocated_freight", "Allocated Freight", "Currency", RO), ("pod_status", "POD Status", "Data", RO), ("delivered_on", "Delivered On", "Datetime", RO)),
		],
		"Sales Invoice": freight("due_date"),
		"Purchase Invoice": [f("delivery_trip", "Delivery Trip", "Link", "bill_date", options="Delivery Trip", read_only=1)],
		"BOM": [f("box_specification", "Box Specification", "Link", "item_name", **SPEC, read_only=1)],
		"Work Order": [f("box_specification", "Box Specification", "Link", "item_name", **SPEC, read_only=1)],
		"Job Card": chain("workstation", ("tool", "Plate / Die Used", "Link", {"options": "Plate and Die"}), ("shift", "Shift", "Link", {"options": "Shift Type"})),
		"Workstation": [f("wastage_target", "Wastage Target %", "Percent", "hour_rate")],
		"Stock Entry": [f("fifo_reason", "FIFO Exception Reason", "Select", "work_order", options="\nCustomer Paper Specification\nReel Width Fit\nOldest Reel Damaged\nOldest Reel Not Accessible\nPart Reel Use-up\nOther")],
		"Issue": chain(
			"issue_type", ("sec_complaint", "Complaint Traceability", "Section Break", {"collapsible": 1}), ("sales_order", "Sales Order", "Link", {"options": "Sales Order"}),
			("delivery_note", "Delivery Note", "Link", {"options": "Delivery Note"}), ("batch_no", "Production Batch", "Link", {"options": "Batch"}), ("defect_qty", "Defective Qty", "Float"),
			("col_complaint", "", "Column Break"), ("defect_category", "Defect Category", "Select", {"options": "\nPrint\nStrength\nDimension\nPasting / Delamination\nMoisture\nShort Quantity\nTransit Damage\nOther"}),
			("root_cause", "Root Cause", "Small Text"), ("corrective_action", "Corrective Action", "Small Text"), ("credit_note", "Credit Note", "Link", {"options": "Sales Invoice"}),
		),
		"Vehicle": chain(
			"model", ("sec_transport", "Transport", "Section Break"), ("ownership", "Ownership", "Select", {"options": "Own\nHired", "default": "Own"}),
			("transporter", "Transporter", "Link", {"options": "Supplier", **HIRED}), ("vehicle_type", "Vehicle Type", "Select", {"options": VEHICLES}),
			("capacity_kg", "Capacity (Kg)", "Float"), ("capacity_cbm", "Capacity (cbm)", "Float"), ("col_transport", "", "Column Break"),
			("rc_upto", "RC Valid Upto", "Date"), ("insurance_upto", "Insurance Valid Upto", "Date"), ("fitness_upto", "Fitness Valid Upto", "Date"),
			("permit_upto", "Permit Valid Upto", "Date"), ("puc_upto", "Pollution Certificate Valid Upto", "Date"),
		),
		"Delivery Trip": chain(
			"departure_time", ("sec_transport", "Vehicle and Freight", "Section Break"), ("ownership", "Vehicle Ownership", "Data", {"read_only": 1}),
			("vehicle_type", "Vehicle Type", "Data", {"read_only": 1}), ("capacity_kg", "Capacity (Kg)", "Float", {"read_only": 1}), ("total_weight", "Load (Kg)", "Float", RO),
			("route", "Route", "Link", {"options": "Transport Route"}), ("lr_no", "Lorry Receipt No", "Data", SUB), ("tracking_link", "Tracking Link", "Data", SUB),
			("col_freight", "", "Column Break"), ("transporter", "Transporter", "Link", {"options": "Supplier", **HIRED}), ("rate_card", "Rate Card", "Link", {"options": "Freight Rate Card", "read_only": 1, **HIRED}),
			("contracted_freight", "Contracted Freight", "Currency", {**RO, **HIRED}), ("freight_amount", "Agreed Freight", "Currency", HIRED),
			("rate_override_reason", "Reason for Different Rate", "Data", HIRED), ("rate_approved_by", "Rate Approved By", "Link", {"options": "User", **RO, **HIRED}),
			("detention", "Detention / Waiting Charges", "Currency", {**SUB, **HIRED}), ("total_cost", "Total Trip Cost", "Currency", {**RO, "allow_on_submit": 1}),
			("sec_own", "Own Vehicle Trip Sheet", "Section Break", OWN), ("start_odometer", "Start Odometer", "Float"), ("end_odometer", "End Odometer", "Float", SUB),
			("distance_km", "Distance (Km)", "Float", {**RO, "allow_on_submit": 1}), ("driver_advance", "Driver Advance", "Currency", SUB), ("backload", "Return / Back-load", "Small Text", SUB),
			("col_own", "", "Column Break"), ("fuel_litres", "Fuel (Litres)", "Float", SUB), ("fuel_cost", "Fuel Cost", "Currency", SUB), ("mileage", "Km per Litre", "Float", {**RO, "allow_on_submit": 1}),
			("toll", "Tolls", "Currency", SUB), ("driver_expense", "Driver Wages / Bhatta", "Currency", SUB), ("other_expense", "Other Expenses", "Currency", SUB),
		),
		"Delivery Stop": chain(
			"delivery_note", ("freight_term", "Freight Term", "Data", {"read_only": 1}), ("weight_kg", "Weight (Kg)", "Float", {"read_only": 1}), ("value", "Value", "Currency", {"read_only": 1}),
			("qty", "Qty", "Float", {"read_only": 1}), ("allocated_freight", "Allocated Freight", "Currency", {"read_only": 1, "allow_on_submit": 1, "in_list_view": 1}),
			("pod_status", "POD Status", "Select", {"options": "\nPending\nDelivered\nDelivered with Exception\nRefused", "allow_on_submit": 1, "in_list_view": 1}),
			("received_by", "Received By", "Data", {"allow_on_submit": 1}), ("delivered_on", "Delivered On", "Datetime", {"allow_on_submit": 1}),
			("shortage_qty", "Short / Damaged Qty", "Float", {"allow_on_submit": 1}), ("pod_file", "Signed Challan", "Attach", {"allow_on_submit": 1}),
		),
	}


FLUTES = [("A", 1.6, 4.8), ("B", 1.4, 2.5), ("C", 1.5, 3.6), ("E", 1.3, 1.5), ("F", 1.25, 0.8)]
# name, FEFCO, style on Sales Order, die, blank length, blank width, second piece
STYLES = [
	("RSC", "0201", "RSC", 0, "2*(L+W)+J", "W+H+A", None, None, "Regular slotted container: outer flaps meet at the centre"),
	("Half Slotted (HSC)", "0200", "Half Slotted (HSC)", 0, "2*(L+W)+J", "W/2+H+A", None, None, "Open top, flaps at the bottom only"),
	("Full Overlap (FOL)", "0203", "Full Overlap (FOL)", 0, "2*(L+W)+J", "2*W+H+A", None, None, "Outer flaps overlap fully"),
	("Tray and Lid", "0301", "Tray and Lid", 0, "L+2*H+A", "W+2*H+A", "L+2*H+2*A", "W+2*H+2*A", "Telescopic: base and lid"),
	("Tray", "0422", "Tray", 1, "L+2*H+2*A", "W+2*H+2*A", None, None, "Open die-cut tray"),
	("Die Cut Mailer", "0427", "Die Cut", 1, "2*W+3*H+2*A", "L+4*H+2*A", None, None, "Self-locking mailer with tuck lid"),
	("Five Panel Folder", "0410", "Five Panel Folder", 0, "2*W+3*H+J", "L+2*W+A", None, None, "Wraps around long, flat products"),
	("Pad / Sheet", "0900", None, 0, "L", "W", None, None, "Flat pad, layer sheet or partition blank"),
]


def after_install():
	after_migrate()
	for name, factor, height in FLUTES:
		if not frappe.db.exists("Flute Type", name):
			frappe.get_doc({"doctype": "Flute Type", "flute_name": name, "take_up_factor": factor, "height_mm": height}).insert()
	for name, code, so_style, die, bl, bw, sl, sw, desc in STYLES:
		if not frappe.db.exists("Box Style", name):
			frappe.get_doc({
				"doctype": "Box Style", "style_name": name, "fefco_code": code, "sales_order_style": so_style, "needs_die": die, "is_active": 1,
				"blank_length_formula": bl, "blank_width_formula": bw, "second_length_formula": sl, "second_width_formula": sw, "description": desc,
			}).insert()


def after_migrate():
	create_custom_fields(custom_fields(), update=True)
