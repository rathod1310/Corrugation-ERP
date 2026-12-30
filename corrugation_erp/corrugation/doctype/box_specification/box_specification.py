import json
import math

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from corrugation_erp.utils import evaluate_formula, latest_purchase_rate, paper_rate, settings


class BoxSpecification(Document):
	def before_insert(self):
		self.bom = None  # each revision gets its own BOM
		self.item = frappe.db.get_value("Box Specification", self.amended_from, "item") if self.amended_from else None

	def validate(self):
		self.revision = cint(frappe.db.get_value("Box Specification", self.amended_from, "revision")) + 1 if self.amended_from else 0
		for field in ("length_mm", "width_mm", "deckle_mm", "quantity"):
			if flt(self.get(field)) <= 0:
				frappe.throw(_("{0} must be greater than zero").format(_(self.meta.get_label(field))))
		if len(self.layers) != cint(self.ply):
			frappe.throw(_("A {0} ply board needs {0} layers, {1} entered").format(self.ply, len(self.layers)))
		self.calculate()

	def before_submit(self):
		if flt(self.required_bs) and flt(self.bursting_strength) < flt(self.required_bs):
			frappe.throw(
				_("Calculated bursting strength {0} is below the required {1}. Change the paper combination.").format(
					self.bursting_strength, self.required_bs
				)
			)

	def before_cancel(self):
		if frappe.db.exists("Work Order", {"corr_box_specification": self.name, "docstatus": 1, "status": ["not in", ["Completed", "Closed", "Stopped"]]}):
			frappe.throw(_("An open Work Order uses this specification. Close it before revising the design."))
		self.flags.ignore_links = True

	def on_cancel(self):
		# production must only use the approved revision
		if self.bom and frappe.db.get_value("BOM", self.bom, "docstatus") == 1:
			frappe.db.set_value("BOM", self.bom, {"is_active": 0, "is_default": 0})

	def line_rates(self):
		for row in settings().conversion_rates:
			if row.production_line == self.production_line:
				return row
		frappe.throw(_("Add a conversion rate for the {0} line in Corrugation Settings").format(self.production_line))

	def calculate(self):
		s = settings()
		line = self.line_rates()
		self.set_layers()
		self.set_blank(s)

		self.trim_percent = flt(100 * (1 - self.ups * self.blank_width_mm / self.deckle_mm), 2)
		if self.wastage_percent is None or self.is_new() and not flt(self.wastage_percent):
			self.wastage_percent = line.wastage_percent
		yield_factor = (1 - flt(self.trim_percent) / 100) * (1 - flt(self.wastage_percent) / 100)
		if yield_factor <= 0:
			frappe.throw(_("Trim and wastage cannot be 100% or more"))

		self.net_weight = self.gross_weight = self.paper_cost = 0
		strength = 0
		for d in self.layers:
			d.net_kg = flt(self.sheet_area * d.gsm * d.take_up / 1000, 6)
			d.gross_kg = flt(d.net_kg / yield_factor, 6)
			d.rate = paper_rate(d.paper_item)
			d.amount = flt(d.gross_kg * d.rate, 4)
			self.net_weight += d.net_kg
			self.gross_weight += d.gross_kg
			self.paper_cost += d.amount
			# fluting paper contributes half of its own bursting strength
			strength += d.gsm * d.bf / 1000 * (0.5 if d.flute else 1)
		self.bursting_strength = flt(strength, 2)

		amounts = {}
		for item, qty in self.consumables():
			amounts[item] = amounts.get(item, 0) + qty * latest_purchase_rate(item)
		self.glue_cost = flt(amounts.pop(s.glue_item, 0), 4)
		self.ink_cost = flt(amounts.pop(s.ink_item, 0), 4)
		self.other_material_cost = flt(sum(amounts.values()), 4)
		self.conversion_cost = flt(self.gross_weight * flt(line.conversion_rate_per_kg), 4)
		self.overhead_cost = flt(
			(self.paper_cost + self.glue_cost + self.ink_cost + self.other_material_cost + self.conversion_cost)
			* flt(line.overhead_percent) / 100,
			4,
		)
		scrap_rate = min([flt(r.recovery_rate) for r in s.scrap_rates] or [0])
		self.scrap_recovery = flt((self.gross_weight - self.net_weight) * scrap_rate, 4)
		self.total_cost = flt(
			self.paper_cost + self.glue_cost + self.ink_cost + self.other_material_cost + self.conversion_cost
			+ self.overhead_cost + flt(self.tooling_cost) + flt(self.freight_cost) - self.scrap_recovery,
			4,
		)
		if self.margin_percent is None or self.is_new() and not flt(self.margin_percent):
			self.margin_percent = s.default_margin
		self.selling_price = flt(self.total_cost * (1 + flt(self.margin_percent) / 100), 2)

	def set_layers(self):
		for i, d in enumerate(self.layers):
			item = frappe.db.get_value("Item", d.paper_item, ["corr_gsm", "corr_bf", "corr_deckle_mm"], as_dict=True)
			if not item or not item.corr_gsm:
				frappe.throw(_("Row {0}: set GSM and BF on paper item {1}").format(d.idx, d.paper_item))
			if bool(d.flute) != bool(i % 2):
				frappe.throw(_("Row {0}: layers alternate liner, flute, liner. Set Flute only on fluted layers.").format(d.idx))
			if item.corr_deckle_mm and flt(item.corr_deckle_mm) != flt(self.deckle_mm):
				frappe.throw(
					_("Row {0}: {1} is {2} mm wide but the deckle is {3} mm").format(d.idx, d.paper_item, item.corr_deckle_mm, self.deckle_mm)
				)
			d.gsm, d.bf = item.corr_gsm, item.corr_bf
			d.take_up = flt(frappe.db.get_value("Flute Type", d.flute, "take_up_factor")) if d.flute else 1

	def set_blank(self, s):
		style = frappe.get_cached_doc("Box Style", self.box_style)
		thickness = sum(flt(frappe.db.get_value("Flute Type", d.flute, "height_mm")) for d in self.layers if d.flute)
		v = {"L": flt(self.length_mm), "W": flt(self.width_mm), "H": flt(self.height_mm), "J": flt(s.joint_flap_mm), "A": flt(s.allowance_mm), "T": thickness}
		self.blank_length_mm = evaluate_formula(style.blank_length_formula, v)
		self.blank_width_mm = evaluate_formula(style.blank_width_formula, v)
		area = self.blank_length_mm * self.blank_width_mm
		self.second_length_mm = self.second_width_mm = 0
		if style.second_length_formula and style.second_width_formula:
			self.second_length_mm = evaluate_formula(style.second_length_formula, v)
			self.second_width_mm = evaluate_formula(style.second_width_formula, v)
			area += self.second_length_mm * self.second_width_mm
		self.sheet_area = flt(area / 1e6, 6)
		widest = max(self.blank_width_mm, self.second_width_mm)
		self.ups = int((flt(self.deckle_mm) - flt(s.trim_mm)) // widest) if widest > 0 else 0
		if self.ups < 1:
			frappe.throw(_("Blank width {0} mm does not fit a {1} mm deckle").format(widest, self.deckle_mm))

	def consumables(self):
		"""(item, Kg per box) for glue, ink, stitching wire and strapping."""
		s = settings()
		rows = []
		flutes = sum(1 for d in self.layers if d.flute)
		if s.glue_item:
			rows.append((s.glue_item, self.sheet_area * flt(s.glue_gsm) * flutes / 1000))
		if s.ink_item and cint(self.print_colours):
			rows.append((s.ink_item, self.sheet_area * flt(self.print_area_percent) / 100 * flt(s.ink_gsm) * cint(self.print_colours) / 1000))
		if s.stitch_item and self.joint_type == "Stitched":
			pins = math.ceil(flt(self.height_mm) / (flt(s.stitch_pitch_mm) or 70)) + 1
			rows.append((s.stitch_item, pins * flt(s.stitch_gram_per_pin) / 1000))
		if s.strap_item and cint(self.pieces_per_bundle):
			rows.append((s.strap_item, flt(s.strap_gram_per_bundle) / 1000 / cint(self.pieces_per_bundle)))
		return [(item, flt(qty, 6)) for item, qty in rows if flt(qty, 6) > 0]

	@frappe.whitelist()
	def make_item_and_bom(self):
		if self.docstatus != 1:
			frappe.throw(_("Submit (approve) the specification first"))
		if self.bom:
			frappe.throw(_("BOM {0} already exists for this revision").format(self.bom))
		frappe.has_permission("BOM", "create", throw=True)
		s = settings()
		item_code = self.make_item()
		bom = frappe.new_doc("BOM")
		bom.update({
			"item": item_code, "quantity": 1, "company": s.company, "is_active": 1, "is_default": 1,
			"rm_cost_as_per": "Last Purchase Rate", "with_operations": 1, "corr_box_specification": self.name,
			"transfer_material_against": "Work Order", "backflush_based_on": "Material Transferred for Manufacture",
			"routing": self.line_rates().routing,
			"inspection_required": 1 if frappe.db.get_value("Item", item_code, "quality_inspection_template") else 0,
			"quality_inspection_template": frappe.db.get_value("Item", item_code, "quality_inspection_template"),
		})
		positions = ((bom.meta.get_field("items").options and frappe.get_meta("BOM Item").get_field("ply_position") or frappe._dict()).get("options") or "").split("\n")
		merged = {}
		for d in self.layers:
			row = merged.setdefault(d.paper_item, {"item_code": d.paper_item, "qty": 0, "uom": "Kg", "source_warehouse": s.reel_warehouse})
			row["qty"] = flt(row["qty"] + d.gross_kg, 6)
			if len(positions) > 1 and d.position in positions and "ply_position" not in row:
				row["ply_position"] = d.position
		for item, qty in self.consumables():
			merged[item] = {"item_code": item, "qty": qty, "uom": frappe.db.get_value("Item", item, "stock_uom")}
		for row in merged.values():
			bom.append("items", row)
		if bom.routing:
			bom.get_routing()
		bom.insert()
		bom.submit()
		self.db_set({"item": item_code, "bom": bom.name})
		return {"item": item_code, "bom": bom.name}

	def make_item(self):
		s = settings()
		previous = frappe.db.get_value("Box Specification", self.amended_from, "item") if self.amended_from else None
		if previous:
			frappe.db.set_value("Item", previous, {"corr_box_specification": self.name, "weight_per_unit": self.net_weight})
			return previous
		frappe.has_permission("Item", "create", throw=True)
		item = frappe.new_doc("Item")
		item.update({
			"item_code": f"BOX-{self.name.split('BOX-SPEC-')[-1]}", "item_name": self.box_name[:140], "item_group": "Products",
			"stock_uom": "Nos", "is_stock_item": 1, "include_item_in_manufacturing": 1, "has_batch_no": 1, "create_new_batch": 1,
			"batch_number_series": "FG-.YY.-.#####", "gst_hsn_code": "48191010", "valuation_method": "FIFO",
			"weight_per_unit": self.net_weight, "weight_uom": "Kg", "corr_box_specification": self.name,
			"description": f"{self.box_name}: {self.box_style}, {flt(self.length_mm):g} x {flt(self.width_mm):g} x {flt(self.height_mm):g} mm, {self.ply} ply, {cint(self.print_colours)} colour, {self.joint_type}",
			"quality_inspection_template": "Finished Box Inspection" if frappe.db.exists("Quality Inspection Template", "Finished Box Inspection") else None,
		})
		item.append("item_defaults", {"company": s.company, "default_warehouse": s.fg_warehouse})
		item.insert()
		return item.name

	@frappe.whitelist()
	def what_if(self, papers, margin_percent=None):
		"""Cost with other papers ({row idx: item}); nothing is saved."""
		self.check_permission("read")
		trial = frappe.copy_doc(self)
		trial.bom = trial.item = None
		papers = json.loads(papers) if isinstance(papers, str) else papers
		for d in trial.layers:
			d.paper_item = papers.get(str(d.idx)) or d.paper_item
		if margin_percent not in (None, ""):
			trial.margin_percent = flt(margin_percent)
		trial.calculate()
		keys = ("gross_weight", "bursting_strength", "paper_cost", "total_cost", "selling_price")
		return {"current": {k: self.get(k) for k in keys}, "what_if": {k: trial.get(k) for k in keys}}


@frappe.whitelist()
def make_quotation(source_name):
	spec = frappe.get_doc("Box Specification", source_name)
	spec.check_permission("read")
	if spec.docstatus != 1 or not spec.item:
		frappe.throw(_("Approve the specification and create its item and BOM first"))
	q = frappe.new_doc("Quotation")
	q.update({"quotation_to": "Customer", "party_name": spec.customer, "company": settings().company, "opportunity": spec.opportunity})
	q.append("items", {"item_code": spec.item, "qty": spec.quantity, "uom": "Nos", "rate": spec.selling_price, "corr_box_specification": spec.name})
	q.selling_price_list = (
		frappe.db.get_value("Customer", spec.customer, "default_price_list")
		or frappe.db.get_single_value("Selling Settings", "selling_price_list")
		or frappe.db.get_value("Price List", {"selling": 1, "enabled": 1})
	)
	q.run_method("set_missing_values")
	q.items[0].rate = spec.selling_price
	q.run_method("calculate_taxes_and_totals")
	return q
