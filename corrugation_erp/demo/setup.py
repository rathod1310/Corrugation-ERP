"""Company and masters for the corrugation demo. Safe to run again: existing records are kept.

bench --site <site> execute corrugation_erp.demo.setup.run
Rates, GSTINs, vehicles and people are sample values to be replaced with the client's own."""

import frappe
from frappe.utils import flt

COMPANY, ABBR = "Sakshi Polymers", "SP"
W = lambda name: f"{name} - {ABBR}"
GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin(state, pan):
	"""Dummy GSTIN with a valid check digit."""
	base, total = f"{state}{pan}1Z", 0
	for i, ch in enumerate(base):
		p = GST_CHARS.index(ch) * (2 if i % 2 else 1)
		total += p // 36 + p % 36
	return base + GST_CHARS[(36 - total % 36) % 36]


def add(doctype, name=None, filters=None, **values):
	found = frappe.db.exists(doctype, filters or name)
	if found:
		return found
	doc = frappe.new_doc(doctype)
	doc.update(values)
	if name and doc.meta.autoname and doc.meta.autoname.startswith("field:"):
		doc.set(doc.meta.autoname[6:], name)
	doc.insert(ignore_permissions=True)
	return doc.name


def run():
	company()
	warehouses_accounts()
	workstations()
	items()
	quality()
	settings()
	parties()
	transport()
	glue()
	controls()
	frappe.db.commit()


def company():
	if frappe.db.exists("Company", COMPANY):
		return
	frappe.get_doc({
		"doctype": "Company", "company_name": COMPANY, "abbr": ABBR, "default_currency": "INR", "country": "India", "valuation_method": "FIFO",
		"gst_category": "Registered Regular", "gstin": gstin("24", "AAACS0000A"), "default_gst_rate": "18.0",
		"create_chart_of_accounts_based_on": "Standard Template", "chart_of_accounts": "India - Chart of Accounts",
	}).insert()
	add("Address", filters={"address_title": COMPANY}, address_title=COMPANY, address_type="Billing", address_line1="Plot 1, Industrial Estate (sample)", city="Ahmedabad", state="Gujarat", pincode="380001",
		country="India", gstin=gstin("24", "AAACS0000A"), gst_category="Registered Regular", is_your_company_address=1, links=[{"link_doctype": "Company", "link_name": COMPANY}])


def warehouses_accounts():
	root = frappe.db.get_value("Warehouse", {"company": COMPANY, "is_group": 1, "parent_warehouse": ["in", ["", None]]})
	for name in ("Reel Store", "Chemical and Consumable Store", "Glue Kitchen", "Production WIP", "Box Godown", "Scrap Yard", "Bale Store", "Rejected Stock"):
		add("Warehouse", filters={"warehouse_name": name, "company": COMPANY}, warehouse_name=name, company=COMPANY, parent_warehouse=root,
			is_rejected_warehouse=1 if name == "Rejected Stock" else 0)
	parent = lambda n: frappe.db.get_value("Account", {"company": COMPANY, "account_name": n, "is_group": 1})
	for name, group, kind in (
		("Scrap Recovery", "Direct Expenses", ""), ("Freight Outward", "Direct Expenses", ""), ("Freight Recovered", "Direct Income", ""), ("Scrap Sales", "Direct Income", ""),
		("Inward Freight Absorbed", "Stock Expenses", "Expenses Included In Valuation"), ("HDFC Bank Current", "Bank Accounts", "Bank"),
	):
		add("Account", filters={"account_name": name, "company": COMPANY}, account_name=name, company=COMPANY, parent_account=parent(group), account_type=kind)
	doc = frappe.get_doc("Company", COMPANY)
	doc.default_bank_account = W("HDFC Bank Current")
	doc.save()
	for p in ("Cheque", "NEFT"):
		add("Mode of Payment", p, mode_of_payment=p, type="Bank")


# operation, workstation, line, hourly cost, minutes per box, wastage target
MACHINES = [
	("Corrugation (5 Ply Line)", "Auto Corrugator 5 Ply", "Automated", 6000, 0.012, 4), ("Flexo Print and Slot", "Flexo Printer Slotter", "Automated", 2400, 0.015, 2),
	("Fold and Glue", "Folder Gluer", "Automated", 1500, 0.015, 1), ("Box Inspection", "QC Table SP", "Automated", 300, 0.01, 0), ("Bundle and Strap", "Strapping Machine SP", "Automated", 400, 0.01, 0),
	("Single Facer Corrugation", "Single Facer SP", "Manual", 900, 0.04, 5), ("Sheet Pasting (Manual)", "Pasting Machine SP", "Manual", 450, 0.05, 2), ("Press and Dry", "Sheet Press SP", "Manual", 250, 0.03, 0),
	("Rotary Cut and Crease", "Rotary Cutter SP", "Manual", 350, 0.04, 3), ("Slotting (Manual)", "Slotter SP", "Manual", 300, 0.06, 3), ("Die Punching", "Die Punching Machine SP", "Manual", 500, 0.06, 6),
	("Stitching (Manual)", "Stitching Machine SP", "Manual", 200, 0.2, 0),
]


def workstations():
	for op, ws, _line, cost, _m, target in MACHINES:
		if not frappe.db.exists("Workstation", ws):
			doc = frappe.new_doc("Workstation")
			doc.update({"workstation_name": ws, "production_capacity": 1, "corr_wastage_target": target})
			doc.append("working_hours", {"start_time": "08:00:00", "end_time": "20:00:00", "enabled": 1})
			doc.append("workstation_costs", {"operating_component": component(), "operating_cost": cost})
			doc.insert()
		add("Operation", op, filters={"name": op}, __newname=op, workstation=ws)
	manual = ["Single Facer Corrugation", "Sheet Pasting (Manual)", "Press and Dry", "Rotary Cut and Crease", "Slotting (Manual)", "Stitching (Manual)", "Box Inspection", "Bundle and Strap"]
	for name, ops in (("Automated Line", [m[0] for m in MACHINES if m[2] == "Automated"]), ("Manual Line", manual), ("Manual Die Cut Line", [*manual[:3], "Die Punching", "Box Inspection", "Bundle and Strap"])):
		if frappe.db.exists("Routing", name):
			continue
		doc = frappe.new_doc("Routing")
		doc.routing_name = name
		by = {m[0]: m for m in MACHINES}
		for i, op in enumerate(ops, 1):
			doc.append("operations", {"operation": op, "workstation": by[op][1], "time_in_mins": by[op][4], "sequence_id": i, "hour_rate": by[op][3], "set_cost_based_on_bom_qty": 1})
		doc.insert()


def component():
	name = "Conversion Cost"
	if not frappe.db.exists("Workstation Operating Component", name):
		doc = frappe.new_doc("Workstation Operating Component")
		doc.component_name = name
		doc.append("accounts", {"company": COMPANY, "expense_account": frappe.db.get_value("Company", COMPANY, "default_operating_cost_account") or frappe.db.get_value("Company", COMPANY, "default_expense_account")})
		doc.insert()
	return name


PAPERS = [("Kraft", 120, 18, 34), ("Kraft", 150, 20, 37), ("Kraft", 180, 22, 40), ("Golden Kraft", 150, 22, 43), ("White Top", 140, 18, 56)]
DECKLES = [1100, 1300]


def paper(kind, gsm, bf, deckle):
	return f"PAPER-{kind.upper().replace(' ', '')}-{gsm}GSM-{bf}BF-{deckle}MM"


def items():
	for group in ("Paper Reels", "Glue and Chemicals", "Packing Consumables"):
		add("Item Group", group, item_group_name=group, parent_item_group="Raw Material")
	# some sites copy Maintain Stock from the item group
	add("Item Group", "Process Utilities", item_group_name="Process Utilities", parent_item_group="All Item Groups", custom_maintain_stock=0)
	store = lambda wh: [{"company": COMPANY, "default_warehouse": W(wh)}]
	for hsn in ("48041100", "35051090", "28151110", "28401900", "32151190", "72172010", "39202020", "48191010", "47079000", "996511"):
		if not frappe.db.exists("GST HSN Code", hsn):
			frappe.throw(f"HSN {hsn} is missing")
	for kind, gsm, bf, rate in PAPERS:
		for deckle in DECKLES:
			code = paper(kind, gsm, bf, deckle)
			add("Item", code, item_code=code, item_name=f"{kind} {gsm} GSM {bf} BF, {deckle} mm", item_group="Paper Reels", stock_uom="Kg", is_stock_item=1, valuation_method="FIFO", gst_hsn_code="48041100",
				has_batch_no=1, create_new_batch=1, batch_number_series="REEL-.YY.-.#####", standard_rate=rate, corr_gsm=gsm, corr_bf=bf, corr_deckle_mm=deckle, corr_paper_grade=kind,
				inspection_required_before_purchase=1, item_defaults=store("Reel Store"))
	for code, name, group, uom, hsn, rate, wh in (
		("CHEM-STARCH", "Maize Starch Powder", "Glue and Chemicals", "Kg", "35051090", 42, "Chemical and Consumable Store"), ("CHEM-CAUSTIC", "Caustic Soda Flakes", "Glue and Chemicals", "Kg", "28151110", 55, "Chemical and Consumable Store"),
		("CHEM-BORAX", "Borax", "Glue and Chemicals", "Kg", "28401900", 90, "Chemical and Consumable Store"), ("GLUE-CORR", "Corrugation Glue (Prepared)", "Glue and Chemicals", "Kg", "35051090", 12, "Glue Kitchen"),
		("INK-FLEXO", "Flexo Ink", "Packing Consumables", "Kg", "32151190", 260, "Chemical and Consumable Store"), ("WIRE-STITCH", "Stitching Wire", "Packing Consumables", "Kg", "72172010", 82, "Chemical and Consumable Store"),
		("STRAP-PP", "PP Strapping", "Packing Consumables", "Kg", "39202020", 95, "Chemical and Consumable Store"),
	):
		add("Item", code, item_code=code, item_name=name, item_group=group, stock_uom=uom, is_stock_item=1, valuation_method="FIFO", gst_hsn_code=hsn, standard_rate=rate, item_defaults=store(wh))
	add("Item", "CHEM-WATER", item_code="CHEM-WATER", item_name="Process Water", item_group="Process Utilities", stock_uom="Kg", is_stock_item=0, gst_hsn_code="35051090", item_defaults=store("Glue Kitchen"))
	for code, name in (("SCRAP-TRIM", "Paper Trim"), ("SCRAP-CORE", "Paper Core"), ("SCRAP-MIXED", "Mixed Paper Waste"), ("SCRAP-PRINTED", "Printed Box Waste")):
		add("Item", code, item_code=code, item_name=name, item_group="Scrap", stock_uom="Kg", is_stock_item=1, valuation_method="FIFO", gst_hsn_code="47079000", item_defaults=store("Scrap Yard"))
	add("Item", "BALE-PAPER", item_code="BALE-PAPER", item_name="Baled Waste Paper", item_group="Scrap", stock_uom="Kg", is_stock_item=1, valuation_method="FIFO", gst_hsn_code="47079000", has_batch_no=1, create_new_batch=0,
		item_defaults=[{"company": COMPANY, "default_warehouse": W("Bale Store"), "income_account": W("Scrap Sales")}])
	add("Item", "SRV-FREIGHT", item_code="SRV-FREIGHT", item_name="Freight Outward", item_group="Services", stock_uom="Nos", is_stock_item=0, gst_hsn_code="996511",
		item_defaults=[{"company": COMPANY, "default_warehouse": W("Box Godown"), "expense_account": W("Freight Outward"), "income_account": W("Freight Recovered")}])


def quality():
	def template(name, rows):
		if frappe.db.exists("Quality Inspection Template", name):
			return
		doc = frappe.new_doc("Quality Inspection Template")
		doc.quality_inspection_template_name = name
		for param, low, high in rows:
			add("Quality Inspection Parameter", param, parameter=param)
			doc.append("item_quality_inspection_parameter", {"specification": param, "numeric": 1, "min_value": low, "max_value": high})
		doc.insert()

	template("Paper Reel Inspection", [("GSM Deviation %", -5, 5), ("Bursting Factor Deviation %", -5, 10), ("Moisture %", 5, 9), ("Cobb (g/sqm)", 20, 60)])
	template("Finished Box Inspection", [("Bursting Strength (Kg/sqcm)", 5, 30), ("Box Compression (Kgf)", 150, 1000), ("Box Moisture %", 5, 10), ("Dimension Deviation (mm)", -3, 3)])
	for code in frappe.get_all("Item", {"item_group": "Paper Reels"}, pluck="name"):
		frappe.db.set_value("Item", code, "quality_inspection_template", "Paper Reel Inspection")


def settings():
	s = frappe.get_doc("Corrugation Settings")
	if s.company == COMPANY and s.conversion_rates:
		return
	s.update({
		"company": COMPANY, "enforce_fifo_valuation": 1, "enforce_fifo_sequence": 1, "fifo_approver_role": "Stock Manager", "rate_basis": "Latest Purchase Rate", "default_margin": 12,
		"glue_item": "GLUE-CORR", "ink_item": "INK-FLEXO", "stitch_item": "WIRE-STITCH", "strap_item": "STRAP-PP", "glue_gsm": 25,
		"reel_warehouse": W("Reel Store"), "wip_warehouse": W("Production WIP"), "fg_warehouse": W("Box Godown"), "scrap_warehouse": W("Scrap Yard"),
		"scrap_recovery_account": W("Scrap Recovery"), "freight_item": "SRV-FREIGHT", "freight_allocation_basis": "Weight",
	})
	s.append("conversion_rates", {"production_line": "Automated", "conversion_rate_per_kg": 4.5, "overhead_percent": 4, "wastage_percent": 3, "routing": "Automated Line"})
	s.append("conversion_rates", {"production_line": "Manual", "conversion_rate_per_kg": 6.5, "overhead_percent": 5, "wastage_percent": 5, "routing": "Manual Line"})
	for item, rate in (("SCRAP-TRIM", 14), ("SCRAP-CORE", 10), ("SCRAP-MIXED", 12), ("SCRAP-PRINTED", 11)):
		s.append("scrap_rates", {"scrap_item": item, "recovery_rate": rate})
	s.save()


def party(kind, name, state_code, state, city, pin, pan, **extra):
	if frappe.db.exists(kind, name):
		return
	number = gstin(state_code, pan)
	doc = frappe.new_doc(kind)
	doc.update({f"{kind.lower()}_name": name, f"{kind.lower()}_type": "Company", "gstin": number, "gst_category": "Registered Regular", **extra})
	doc.insert()
	add("Address", filters={"address_title": name}, address_title=name, address_type="Billing", address_line1="Sample address", city=city, state=state, pincode=pin, country="India", gstin=number, gst_category="Registered Regular",
		is_primary_address=1, is_shipping_address=1, links=[{"link_doctype": kind, "link_name": name}])


def parties():
	group = frappe.db.get_value("Customer Group", {"is_group": 0, "name": "Commercial"}) or frappe.db.get_value("Customer Group", {"is_group": 0})
	territory = "India" if frappe.db.exists("Territory", "India") else frappe.db.get_value("Territory", {"is_group": 0})
	party("Customer", "Demo Foods Pvt Ltd", "24", "Gujarat", "Vadodara", "390001", "AAACD0001A", customer_group=group, territory=territory, corr_freight_term="We Bear - Included in Price", credit_limits=[{"company": COMPANY, "credit_limit": 1500000}])
	party("Customer", "Demo Appliances Ltd", "27", "Maharashtra", "Mumbai", "400001", "AAACD0002A", customer_group=group, territory=territory, corr_freight_term="We Pay and Recover", credit_limits=[{"company": COMPANY, "credit_limit": 1000000}])
	party("Customer", "Demo Waste Paper Traders", "24", "Gujarat", "Ahmedabad", "380001", "AAACD0003A", customer_group=group, territory=territory, corr_freight_term="Customer Arranges Vehicle")
	sg = frappe.db.get_value("Supplier Group", {"name": "Raw Material"}) or frappe.db.get_value("Supplier Group", {"is_group": 0})
	party("Supplier", "Demo Kraft Mills", "24", "Gujarat", "Vapi", "396191", "AAACD0011A", supplier_group=sg)
	party("Supplier", "Demo Paper Traders", "24", "Gujarat", "Morbi", "363641", "AAACD0012A", supplier_group=sg)
	party("Supplier", "Demo Chemicals", "24", "Gujarat", "Ankleshwar", "393002", "AAACD0013A", supplier_group=sg)
	party("Supplier", "Demo Roadlines", "24", "Gujarat", "Ahmedabad", "380001", "AAACD0014A", supplier_group=sg, is_transporter=1)


def transport():
	for name, to, km, hrs in (("Ahmedabad - Vadodara", "Vadodara", 115, 3), ("Ahmedabad - Mumbai", "Mumbai", 525, 12)):
		add("Transport Route", name, route_name=name, from_place="Ahmedabad", to_place=to, distance_km=km, transit_hours=hrs)
	valid = {f"corr_{k}_upto": "2027-10-31" for k in ("rc", "insurance", "fitness", "permit", "puc")}
	add("Vehicle", "GJ01XX0001", license_plate="GJ01XX0001", make="Sample", model="19 ft", last_odometer=48200, fuel_type="Diesel", uom="Litre", company=COMPANY, corr_ownership="Own", corr_vehicle_type="Truck 19 ft", corr_capacity_kg=7000, **valid)
	add("Vehicle", "GJ01XX0002", license_plate="GJ01XX0002", make="Sample", model="32 ft", last_odometer=1, fuel_type="Diesel", uom="Litre", corr_ownership="Hired", corr_transporter="Demo Roadlines", corr_vehicle_type="Truck 32 ft", corr_capacity_kg=15000, **valid)
	add("Driver", filters={"full_name": "Demo Driver (Own)"}, full_name="Demo Driver (Own)", status="Active", license_number="GJ01-SAMPLE-1", expiry_date="2029-03-31")
	add("Driver", filters={"full_name": "Demo Driver (Hired)"}, full_name="Demo Driver (Hired)", status="Active", transporter="Demo Roadlines", license_number="GJ01-SAMPLE-2", expiry_date="2028-03-31")
	for route, rate in (("Ahmedabad - Mumbai", 18000), ("Ahmedabad - Vadodara", 7500)):
		add("Freight Rate Card", filters={"transporter": "Demo Roadlines", "route": route}, transporter="Demo Roadlines", route=route, vehicle_type="Truck 32 ft", basis="Per Trip", rate=rate, valid_from="2026-04-01", valid_upto="2027-03-31")


def glue():
	if frappe.db.exists("Glue Formulation", {"formulation_name": "Stein-Hall Standard"}):
		return
	doc = frappe.new_doc("Glue Formulation")
	doc.update({"formulation_name": "Stein-Hall Standard", "glue_item": "GLUE-CORR", "effective_from": "2026-04-01", "viscosity_min": 25, "viscosity_max": 45, "gel_temp_min": 58, "gel_temp_max": 64, "solids_min": 20, "solids_max": 28})
	for i, (item, qty, how) in enumerate((("CHEM-WATER", 76.5, "Heat to 40 C"), ("CHEM-STARCH", 22.5, "Add slowly under stirring"), ("CHEM-CAUSTIC", 0.6, "Dissolve separately, add in 5 minutes"), ("CHEM-BORAX", 0.4, "Add last, stir 15 minutes")), 1):
		doc.append("ingredients", {"item_code": item, "qty_per_100_kg": qty, "sequence": i, "instruction": how})
	doc.insert()
	doc.submit()


def controls():
	"""Value limits use the standard Authorization Rule, limited to this company."""
	# site-wide: one receipt row per reel needs the same paper on several rows
	frappe.db.set_single_value("Buying Settings", "allow_multiple_items", 1)
	for transaction, value, role in (("Purchase Order", 1000000, "Purchase Manager"), ("Sales Order", 1500000, "Sales Manager")):
		add("Authorization Rule", filters={"transaction": transaction, "company": COMPANY}, transaction=transaction, based_on="Grand Total", company=COMPANY, value=value, approving_role=role,
			system_role="Purchase User" if transaction == "Purchase Order" else "Sales User")
