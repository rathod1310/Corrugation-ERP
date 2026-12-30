"""Data for the Box Planner web page (/box-planner). READ ONLY: every method is a GET and nothing is ever saved.

The Box Specification's own rules run on an unsaved document, so the figures match the real form."""

import json
import math

import frappe
from frappe import _
from frappe.utils import cint, flt

from corrugation_erp.utils import latest_purchase_rate, settings

POSITIONS = {3: ["Top Liner", "Flute 1", "Bottom Liner"], 5: ["Top Liner", "Flute 1", "Middle Liner", "Flute 2", "Bottom Liner"]}
SIZE = ("length_mm", "width_mm", "height_mm")
NUMBERS = (*SIZE, "quantity", "print_area_percent", "freight_cost", "tooling_cost", "required_bs", "margin_percent", "wastage_percent")
REEL_ROUND = 100  # Kg; reels are bought whole


def guard():
	frappe.has_permission("Box Specification", "create", throw=True)


def grade_of(p):
	return f"{p.corr_paper_grade}|{flt(p.corr_gsm):g}|{flt(p.corr_bf):g}"


def papers():
	return frappe.get_all(
		"Item", {"corr_gsm": [">", 0], "disabled": 0}, ["name", "item_name", "corr_paper_grade", "corr_gsm", "corr_bf", "corr_deckle_mm"],
		order_by="corr_paper_grade, corr_gsm, corr_bf",
	)


def gst_percent():
	template = frappe.db.get_value("Sales Taxes and Charges Template", {"company": settings().company, "disabled": 0, "tax_category": "In-State"})
	return sum(flt(t.rate) for t in frappe.get_doc("Sales Taxes and Charges Template", template).taxes) if template else 0


@frappe.whitelist(methods=["GET"])
def masters():
	guard()
	s = settings()
	grades = {}
	for p in papers():
		g = grades.setdefault(grade_of(p), {"key": grade_of(p), "label": f"{p.corr_paper_grade} {flt(p.corr_gsm):g} GSM, {flt(p.corr_bf):g} BF", "widths": []})
		g["widths"].append(flt(p.corr_deckle_mm))
	return {
		"company": s.company, "gst": gst_percent(), "margin": flt(s.default_margin), "grades": list(grades.values()),
		"widths": sorted({w for g in grades.values() for w in g["widths"]}),
		"styles": frappe.get_all("Box Style", {"is_active": 1}, ["name", "description", "needs_die"], order_by="fefco_code"),
		"flutes": frappe.get_all("Flute Type", ["name", "height_mm"], order_by="height_mm desc"),
		"lines": [r.production_line for r in s.conversion_rates],
		"customers": frappe.get_list("Customer", {"disabled": 0}, ["name", "corr_freight_term"], order_by="name", limit=500),
		"freight_terms": [o for o in (frappe.get_meta("Sales Order").get_field("corr_freight_term").options or "").split("\n") if o],
		"recent": frappe.get_list("Box Specification", {"docstatus": 1}, ["name", "box_name", "customer"], order_by="creation desc", limit=15),
	}


# ---- calculation ----
def build(data, width):
	"""Unsaved Box Specification for one reel width."""
	ply = cint(data.get("ply"))
	doc = frappe.new_doc("Box Specification")
	doc.update({k: data.get(k) for k in ("box_name", "customer", "box_style", "joint_type", "production_line")})
	doc.update({k: flt(data.get(k)) for k in NUMBERS if data.get(k) not in (None, "")})
	doc.update({"ply": str(ply), "deckle_mm": width, "print_colours": cint(data.get("print_colours")), "pieces_per_bundle": cint(data.get("pieces_per_bundle"))})
	by_key = {(grade_of(p), flt(p.corr_deckle_mm)): p.name for p in papers()}
	rows = data.get("layers") or []
	if ply not in (3, 5, 7, 9) or len(rows) != ply:
		frappe.throw(_("Select 3, 5, 7 or 9 ply and a paper for every layer"))
	for i, r in enumerate(rows):
		item = by_key.get((r.get("grade"), flt(width)))
		if not item:
			return None  # this paper is not kept in this width
		position = POSITIONS[ply][i] if ply in POSITIONS else (f"Flute {(i + 1) // 2}" if i % 2 else f"Liner {i // 2 + 1}")
		doc.append("layers", {"position": position, "paper_item": item, "flute": r.get("flute") if i % 2 else None})
	return doc


def best(data):
	"""The chosen reel width, or the cheapest one that fits."""
	if not data.get("box_style"):
		frappe.throw(_("Select the box style"))
	flat = "pad" in (data.get("box_style") or "").lower()
	for field, label in (("length_mm", _("Length")), ("width_mm", _("Width")), ("height_mm", _("Height")), ("quantity", _("Quantity"))):
		if flt(data.get(field)) <= 0 and not (flat and field == "height_mm"):
			frappe.throw(_("{0} must be more than zero").format(label))
	widths = [flt(data["deckle_mm"])] if flt(data.get("deckle_mm")) else sorted({flt(p.corr_deckle_mm) for p in papers()})
	found, error = [], None
	for width in widths:
		doc = build(data, width)
		if not doc:
			error = error or _("One of the selected papers is not available in {0} mm width").format(f"{width:g}")
			continue
		try:
			doc.calculate()
			found.append(doc)
		except frappe.ValidationError as e:
			error = str(e)
			frappe.clear_last_message()
	if not found:
		frappe.throw(error or _("No paper reel fits this box"))
	return min(found, key=lambda d: d.total_cost)


@frappe.whitelist(methods=["GET"])
def calculate(data):
	guard()
	return result(best(json.loads(data)))


def available(item):
	"""Stock plus what is on order, less what other jobs need."""
	warehouse = default_warehouse(item)
	return max(0, flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": warehouse}, "projected_qty"))) if warehouse else 0


def materials(doc):
	"""BOM lines for the whole order, with what has to be bought."""
	qty, glue = flt(doc.quantity), settings().glue_item
	need = {}
	for d in doc.layers:
		need[d.paper_item] = need.get(d.paper_item, 0) + flt(d.gross_kg)
	kinds = dict.fromkeys(need, "paper")
	for item, per_box in doc.consumables():
		need[item] = need.get(item, 0) + per_box
		kinds.setdefault(item, "glue" if item == glue else "other")
	rows = []
	for item, per_box in need.items():
		total, have, rate = per_box * qty, available(item), latest_purchase_rate(item)
		short = max(0, total - have)
		buy = 0 if kinds[item] == "glue" else math.ceil(short / REEL_ROUND) * REEL_ROUND if kinds[item] == "paper" else math.ceil(short)
		rows.append({
			"item": item, "name": frappe.db.get_value("Item", item, "item_name"), "kind": kinds[item], "per_box": flt(per_box, 6), "need": flt(total, 3),
			"available": flt(have, 3), "short": flt(short, 3), "buy": buy, "rate": rate, "amount": flt(total * rate, 2),
		})
	return rows


def glue_plan(rows):
	"""Formula for the glue this order needs. Ingredients are worked out for the part not already prepared."""
	row = next((r for r in rows if r["kind"] == "glue"), None)
	name = row and frappe.db.get_value("Glue Formulation", {"docstatus": 1, "is_active": 1, "glue_item": row["item"]}, order_by="effective_from desc, creation desc")
	if not name:
		return None
	f = frappe.get_doc("Glue Formulation", name)
	cook = math.ceil(row["short"])
	out = []
	for d in sorted(f.ingredients, key=lambda d: d.sequence or d.idx):
		info = frappe.db.get_value("Item", d.item_code, ["item_name", "is_stock_item"], as_dict=True)
		kg, full = flt(d.qty_per_100_kg) * cook / 100, flt(d.qty_per_100_kg) * row["need"] / 100
		have = available(d.item_code) if info.is_stock_item else None
		out.append({
			"item": d.item_code, "name": info.item_name, "percent": flt(d.qty_per_100_kg), "full_kg": flt(full, 3), "kg": flt(kg, 3), "instruction": d.instruction,
			"available": have, "buy": math.ceil(max(0, kg - have)) if info.is_stock_item else 0,
		})
	return {
		"name": f.name, "title": f.formulation_name, "need": row["need"], "ready": row["available"], "cook": cook, "ingredients": out,
		"checks": {k: [flt(f.get(f"{k}_min")), flt(f.get(f"{k}_max"))] for k in ("viscosity", "gel_temp", "solids")},
	}


def process(doc):
	routing = doc.line_rates().routing
	if not routing:
		return []
	return [
		{"operation": o.operation, "workstation": o.workstation, "minutes": flt(flt(o.time_in_mins) * (1 if o.fixed_time else flt(doc.quantity)), 1)}
		for o in frappe.get_doc("Routing", routing).operations
	]


def result(doc):
	s = settings()
	heights = {f.name: flt(f.height_mm) for f in frappe.get_all("Flute Type", ["name", "height_mm"])}
	grades = {p.name: p for p in papers()}
	rows = materials(doc)
	fields = (
		"box_name", "customer", "box_style", "ply", "joint_type", "production_line", *NUMBERS, "print_colours", "pieces_per_bundle", "deckle_mm", "blank_length_mm", "blank_width_mm",
		"second_length_mm", "second_width_mm", "sheet_area", "ups", "trim_percent", "net_weight", "gross_weight", "bursting_strength", "paper_cost", "glue_cost", "ink_cost",
		"other_material_cost", "conversion_cost", "overhead_cost", "scrap_recovery", "total_cost", "selling_price",
	)
	layers = []
	for d in doc.layers:
		p = grades.get(d.paper_item) or frappe.db.get_value("Item", d.paper_item, ["corr_paper_grade", "corr_gsm", "corr_bf"], as_dict=True)
		layers.append({"position": d.position, "flute": d.flute, "paper": d.paper_item, "gsm": d.gsm, "bf": d.bf, "grade": grade_of(p), "paper_grade": p.corr_paper_grade, "height": heights.get(d.flute, 0), "kg": d.gross_kg})
	return {
		"box": {f: doc.get(f) for f in fields}, "layers": layers, "materials": rows, "glue": glue_plan(rows), "process": process(doc),
		"trim_mm": flt(s.trim_mm), "strength_ok": not flt(doc.required_bs) or flt(doc.bursting_strength) >= flt(doc.required_bs),
	}


@frappe.whitelist(methods=["GET"])
def load(spec):
	"""An approved design, to start from."""
	guard()
	doc = frappe.get_doc("Box Specification", spec)
	doc.check_permission("read")
	return result(doc)


def default_warehouse(item):
	return frappe.db.get_value("Item Default", {"parent": item, "company": settings().company}, "default_warehouse")
