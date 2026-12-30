"""Data for the /factory-view page: the whole plant on one screen.

Read only. Each area is sent only when the user may read its doctype (otherwise it is None and the page says so).
No costs or prices are sent: quantities, weights, times and states only."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

DAYS = 30  # look-back window for "recent" figures


def can(doctype):
	return bool(frappe.has_permission(doctype, "read"))


@frappe.whitelist(methods=["GET"])
def get_companies():
	default = frappe.db.get_single_value("Corrugation Settings", "company")
	names = frappe.get_list("Company", pluck="name", order_by="name")
	return {"companies": names, "default": default if default in names else (names[0] if names else None)}


@frappe.whitelist(methods=["GET"])
def get_data(company=None):
	if not can("Work Order"):
		frappe.throw(_("You need read access to Work Order to open the factory view"), frappe.PermissionError)
	settings = frappe.get_cached_doc("Corrugation Settings")
	company = company or settings.company
	if not company or not frappe.get_list("Company", {"name": company}, limit=1):
		frappe.throw(_("Choose a company"))
	c = frappe._dict(company=company, since=add_days(nowdate(), -DAYS), today=getdate(nowdate()), s=settings)
	out = {"company": company, "days": DAYS, "now": str(now_datetime()), "today": nowdate()}
	for key, fn, doctype in SECTIONS:
		out[key] = fn(c) if can(doctype) else None
	return out


# ---------------------------------------------------------------- machines


def machines(c):
	used_by = {}
	for ws, comp in frappe.db.sql("select distinct workstation, company from `tabJob Card` where docstatus < 2 and ifnull(workstation, '') != ''"):
		used_by.setdefault(ws, set()).add(comp)
	ops = {}
	for o in frappe.get_all("Operation", ["name", "workstation"]):
		if o.workstation:
			ops.setdefault(o.workstation, []).append(o.name)

	jobs = frappe.get_all(
		"Job Card", {"docstatus": 0, "company": c.company, "is_corrective_job_card": 0},
		["name", "workstation", "operation", "work_order", "production_item", "item_name", "for_quantity", "total_completed_qty", "status", "expected_start_date"],
		order_by="expected_start_date asc, creation asc", limit=500,
	)
	running = {}
	for r in frappe.db.sql(
		"""select j.workstation, j.name, j.operation, min(l.from_time) since from `tabJob Card Time Log` l join `tabJob Card` j on j.name = l.parent
		where j.docstatus = 0 and j.company = %s and l.from_time is not null and l.to_time is null group by j.workstation, j.name, j.operation""",
		c.company, as_dict=True,
	):
		running.setdefault(r.workstation, []).append(r)
	done = {r.workstation: r for r in frappe.db.sql(
		"""select workstation, sum(total_completed_qty) qty, sum(total_time_in_mins) mins, count(*) jobs, max(actual_end_date) last_end
		from `tabJob Card` where docstatus = 1 and company = %s and posting_date >= %s group by workstation""",
		(c.company, c.since), as_dict=True,
	)}
	recent = {}
	for r in frappe.get_all(
		"Job Card", {"docstatus": 1, "company": c.company, "is_corrective_job_card": 0, "posting_date": [">=", c.since]},
		["name", "workstation", "operation", "work_order", "item_name", "total_completed_qty", "actual_end_date"], order_by="actual_end_date desc, modified desc", limit=300,
	):
		if len(recent.setdefault(r.workstation, [])) < 2:
			recent[r.workstation].append(r)
	waste = {}
	if can("Production Wastage"):
		waste = {r.workstation: r for r in frappe.db.sql(
			"""select workstation, sum(total_kg) kg, sum(input_kg) input_kg, sum(above_target) above, sum(closure_status = 'Open') open_actions
			from `tabProduction Wastage` where docstatus = 1 and company = %s and posting_date >= %s group by workstation""",
			(c.company, c.since), as_dict=True,
		)}
	msgs = {}
	if can("Machine Interface Log"):
		for ws, status, n in frappe.db.sql(
			"select workstation, status, count(*) from `tabMachine Interface Log` where creation >= %s group by workstation, status", add_days(nowdate(), -7)
		):
			msgs.setdefault(ws, {})[status] = n

	out = []
	for w in frappe.get_all("Workstation", ["name", "status", "workstation_type", "corr_wastage_target"], order_by="name"):
		if w.name in used_by and c.company not in used_by[w.name]:
			continue  # this machine only ever ran jobs for another company
		mine = [j for j in jobs if j.workstation == w.name]
		wst = waste.get(w.name) or {}
		d = done.get(w.name) or {}
		m = msgs.get(w.name, {})
		run = running.get(w.name, [])
		if w.status == "Problem" or m.get("Failed"):
			state = "problem"
		elif w.status == "Maintenance":
			state = "maintenance"
		elif run or w.status in ("Production", "Setup"):
			state = "running"
		elif mine:
			state = "queued"
		else:
			state = "idle"
		out.append({
			"name": w.name, "status": w.status, "type": w.workstation_type, "state": state,
			"operations": sorted({*ops.get(w.name, []), *(j.operation for j in mine if j.operation)}),
			"running": run, "jobs": mine[:12], "recent": recent.get(w.name, []), "open_jobs": len(mine),
			"open_qty": sum(flt(j.for_quantity) - flt(j.total_completed_qty) for j in mine),
			"done_qty": flt(d.get("qty")), "done_mins": flt(d.get("mins")), "done_jobs": cint(d.get("jobs")), "last_end": d.get("last_end"),
			"waste_kg": flt(wst.get("kg")), "waste_input_kg": flt(wst.get("input_kg")), "waste_above": cint(wst.get("above")), "waste_open": cint(wst.get("open_actions")),
			"target": flt(w.corr_wastage_target), "msg_queued": cint(m.get("Queued")), "msg_failed": cint(m.get("Failed")),
		})
	return out


def routings(c):
	"""Production lines in step order, for the machine flow."""
	out = []
	for r in frappe.get_all("Routing", {"disabled": 0}, ["name"], order_by="name"):
		steps = frappe.get_all("BOM Operation", {"parent": r.name, "parenttype": "Routing"}, ["sequence_id", "operation", "workstation"], order_by="sequence_id, idx")
		if steps:
			out.append({"name": r.name, "steps": steps})
	return out


# ---------------------------------------------------------------- stores


def reels(c):
	rows = frappe.db.sql(
		"""select e.batch_no, b.item, i.item_name, i.corr_gsm gsm, i.corr_bf bf, i.corr_deckle_mm deckle, i.corr_paper_grade grade,
			b.corr_inward_date inward, b.corr_quality_status quality, b.corr_location location, b.corr_reserved_sales_order reserved,
			b.corr_supplier_reel_no supplier_reel, e.warehouse, sum(e.qty) qty
		from `tabSerial and Batch Entry` e join `tabStock Ledger Entry` sle on sle.serial_and_batch_bundle = e.parent
		join `tabBatch` b on b.name = e.batch_no join `tabItem` i on i.name = b.item
		where sle.is_cancelled = 0 and sle.company = %s and i.corr_gsm > 0
		group by e.batch_no, e.warehouse having sum(e.qty) > 0.001 order by b.corr_inward_date, e.batch_no""",
		c.company, as_dict=True,
	)
	for r in rows:
		r.age = (c.today - getdate(r.inward)).days if r.inward else None
	return rows


def stores(c):
	rows = frappe.db.sql(
		"""select b.warehouse, b.item_code, i.item_name, i.item_group, b.actual_qty qty, b.reserved_qty, b.stock_uom uom, ifnull(r.warehouse_reorder_level, 0) reorder
		from `tabBin` b join `tabWarehouse` w on w.name = b.warehouse join `tabItem` i on i.name = b.item_code
		left join `tabItem Reorder` r on r.parent = b.item_code and r.warehouse = b.warehouse
		where w.company = %s and b.actual_qty != 0 order by b.warehouse, b.actual_qty desc""",
		c.company, as_dict=True,
	)
	s = c.s
	return {
		"rows": rows,
		"roles": {"reel": s.reel_warehouse, "wip": s.wip_warehouse, "fg": s.fg_warehouse, "scrap": s.scrap_warehouse},
		"glue_item": s.glue_item,
		"warehouses": frappe.get_all("Warehouse", {"company": c.company, "is_group": 0, "disabled": 0}, ["name", "warehouse_name", "is_rejected_warehouse"]),
	}


def glue(c):
	return frappe.get_all(
		"Glue Batch", {"company": c.company, "docstatus": ["<", 2]},
		["name", "posting_date", "formulation", "planned_qty", "actual_qty", "quality_result", "docstatus", "viscosity", "gel_temp", "solids", "production_line", "shift", "work_order"],
		order_by="posting_date desc, creation desc", limit=10,
	)


# ---------------------------------------------------------------- orders and production


def orders(c):
	sos = frappe.get_all(
		"Sales Order", {"company": c.company, "docstatus": 1, "status": ["not in", ["Completed", "Closed", "Cancelled"]]},
		["name", "customer", "transaction_date", "delivery_date", "status", "per_delivered", "total_qty"], order_by="delivery_date asc", limit=100,
	)
	names = [s.name for s in sos] or [""]
	items = {r.parent: r for r in frappe.db.sql(
		"select parent, sum(stock_qty) qty, sum(delivered_qty * conversion_factor) delivered from `tabSales Order Item` where parent in %s group by parent",
		[names], as_dict=True,
	)}
	made = {r.sales_order: r for r in frappe.db.sql(
		"select sales_order, sum(qty) planned, sum(produced_qty) produced from `tabWork Order` where docstatus = 1 and sales_order in %s group by sales_order",
		[names], as_dict=True,
	)}
	for s in sos:
		i, m = items.get(s.name) or {}, made.get(s.name) or {}
		s.update(qty=flt(i.get("qty")) or flt(s.total_qty), delivered=flt(i.get("delivered")), planned=flt(m.get("planned")), produced=flt(m.get("produced")))
		s.late = bool(s.delivery_date and getdate(s.delivery_date) < c.today)
	wos = frappe.get_all(
		"Work Order", {"company": c.company, "docstatus": 1, "status": ["in", ["Not Started", "In Process", "Material Transferred"]]},
		["name", "production_item", "item_name", "qty", "produced_qty", "material_transferred_for_manufacturing", "status", "sales_order", "planned_start_date", "expected_delivery_date", "corr_box_specification"],
		order_by="planned_start_date asc", limit=100,
	)
	count = lambda dt, f: frappe.db.count(dt, f) if can(dt) else None
	return {
		"sales_orders": sos, "work_orders": wos,
		"draft_orders": frappe.db.count("Sales Order", {"company": c.company, "docstatus": 0}),
		"specs": count("Box Specification", {"docstatus": 1}),
		"quotations": count("Quotation", {"company": c.company, "docstatus": 1, "status": "Open"}),
		"samples": count("Sample Request", {"status": ["in", ["Requested", "In Making", "Dispatched", "Revision Required"]]}),
		"plans": count("Production Plan", {"company": c.company, "docstatus": 1, "status": ["in", ["Submitted", "In Process", "Material Requested"]]}),
		"material_requests": count("Material Request", {"company": c.company, "docstatus": 1, "status": ["in", ["Pending", "Partially Ordered"]]}),
	}


def trend(c):
	made = dict(frappe.db.sql(
		"""select se.posting_date, sum(d.transfer_qty) from `tabStock Entry` se join `tabStock Entry Detail` d on d.parent = se.name
		where se.docstatus = 1 and se.purpose = 'Manufacture' and se.company = %s and d.is_finished_item = 1 and se.posting_date >= %s group by se.posting_date""",
		(c.company, c.since),
	))
	sent = {}
	if can("Delivery Note"):
		sent = dict(frappe.db.sql(
			"""select dn.posting_date, sum(d.stock_qty) from `tabDelivery Note` dn join `tabDelivery Note Item` d on d.parent = dn.name
			where dn.docstatus = 1 and dn.is_return = 0 and dn.company = %s and dn.posting_date >= %s group by dn.posting_date""",
			(c.company, c.since),
		))
	days = [add_days(c.since, i) for i in range(DAYS + 1)]
	return [{"date": str(d), "made": flt(made.get(getdate(d))), "sent": flt(sent.get(getdate(d)))} for d in days]


# ---------------------------------------------------------------- gate, dispatch, fleet


def gate(c):
	recent = frappe.get_all(
		"Vehicle Gate Entry", {"company": c.company, "docstatus": ["<", 2], "in_time": [">=", c.since]},
		["name", "direction", "purpose", "vehicle_no", "driver_name", "in_time", "out_time", "docstatus", "turnaround_minutes", "net_weight", "material", "reference_doctype", "reference_name"],
		order_by="in_time desc", limit=60,
	)
	inside = frappe.get_all(
		"Vehicle Gate Entry", {"company": c.company, "docstatus": ["<", 2], "out_time": ["is", "not set"]},
		["name", "direction", "purpose", "vehicle_no", "driver_name", "in_time", "material"], order_by="in_time asc", limit=20,
	)
	return {"recent": recent, "inside": inside}


def dispatch(c):
	trips = frappe.get_all(
		"Delivery Trip", {"company": c.company, "docstatus": ["<", 2], "status": ["!=", "Cancelled"]},
		["name", "status", "docstatus", "vehicle", "driver_name", "departure_time", "corr_total_weight", "corr_capacity_kg", "corr_route", "corr_vehicle_type", "corr_ownership"],
		order_by="departure_time desc", limit=15,
	)
	for t in trips:
		t.stops = frappe.get_all("Delivery Stop", {"parent": t.name, "parenttype": "Delivery Trip"}, ["customer", "delivery_note", "visited"], order_by="idx")
	notes = []
	if can("Delivery Note"):
		notes = frappe.get_all(
			"Delivery Note", {"company": c.company, "docstatus": ["<", 2], "is_return": 0, "posting_date": [">=", c.since]},
			["name", "customer", "posting_date", "total_qty", "docstatus", "status", "corr_pod_status"], order_by="posting_date desc", limit=20,
		)
	return {"trips": trips, "notes": notes}


def fleet(c):
	return frappe.get_all(
		"Vehicle", {},
		["name", "make", "model", "corr_ownership", "corr_vehicle_type", "corr_capacity_kg", "corr_rc_upto", "corr_insurance_upto", "corr_fitness_upto", "corr_permit_upto", "corr_puc_upto"],
		order_by="name", limit=30,
	)


# ---------------------------------------------------------------- scrap, quality, tools, purchase, people


def scrap(c):
	by_item = frappe.db.sql(
		"""select i.item_name label, sum(d.weight_kg) kg from `tabProduction Wastage` w join `tabProduction Wastage Item` d on d.parent = w.name
		join `tabItem` i on i.name = d.scrap_item where w.docstatus = 1 and w.company = %s and w.posting_date >= %s group by d.scrap_item, i.item_name order by kg desc""",
		(c.company, c.since), as_dict=True,
	)
	actions = frappe.get_all(
		"Production Wastage", {"company": c.company, "docstatus": 1, "closure_status": "Open"},
		["name", "work_order", "operation", "workstation", "wastage_percent", "target_percent", "posting_date"], order_by="posting_date desc", limit=20,
	)
	bales = frappe.get_all("Scrap Bale", {"company": c.company, "docstatus": 1}, ["name", "posting_date", "net_weight", "storage_location", "bale_item"], order_by="posting_date desc", limit=10) if can("Scrap Bale") else []
	return {"by_item": by_item, "actions": actions, "bales": bales}


def quality(c):
	qis = frappe.db.sql(
		"""select inspection_type, status, count(*) n from `tabQuality Inspection` where docstatus = 1 and company = %s and report_date >= %s group by inspection_type, status""",
		(c.company, c.since), as_dict=True,
	)
	rejected = frappe.get_all(
		"Quality Inspection", {"docstatus": 1, "company": c.company, "status": "Rejected", "report_date": [">=", c.since]},
		["name", "item_code", "item_name", "inspection_type", "report_date", "reference_type", "reference_name"], order_by="report_date desc", limit=10,
	)
	issues = frappe.get_all(
		"Issue", {"status": ["not in", ["Closed", "Resolved"]]}, ["name", "subject", "status", "customer", "corr_defect_category", "opening_date"], order_by="opening_date desc", limit=10,
	) if can("Issue") else None
	fifo = frappe.get_all(
		"FIFO Exception", {"status": "Pending"}, ["name", "item_code", "selected_batch", "oldest_batch", "reason_code", "creation"], order_by="creation desc", limit=10,
	) if can("FIFO Exception") else None
	return {"inspections": qis, "rejected": rejected, "issues": issues, "fifo": fifo}


def tools(c):
	return frappe.get_all(
		"Plate and Die", {"status": ["!=", "Retired"]},
		["name", "tool_type", "customer", "box_specification", "status", "storage_location", "life_impressions", "used_impressions", "next_maintenance_at", "last_maintenance_date"],
		order_by="tool_type, name", limit=60,
	)


def purchase(c):
	return frappe.get_all(
		"Purchase Order", {"company": c.company, "docstatus": 1, "status": ["in", ["To Receive and Bill", "To Receive"]]},
		["name", "supplier", "schedule_date", "per_received", "status", "total_qty"], order_by="schedule_date asc", limit=20,
	)


def people(c):
	depts = frappe.db.sql(
		"select ifnull(department, '') department, count(*) n from `tabEmployee` where status = 'Active' and company = %s group by department order by n desc",
		c.company, as_dict=True,
	)
	present = None
	if can("Employee Checkin"):
		present = cint(frappe.db.sql(
			"""select count(distinct ec.employee) from `tabEmployee Checkin` ec join `tabEmployee` e on e.name = ec.employee
			where e.company = %s and date(ec.time) = %s""",
			(c.company, c.today),
		)[0][0])
	return {"departments": depts, "active": sum(d.n for d in depts), "checked_in_today": present}


SECTIONS = (
	("machines", machines, "Job Card"),
	("routings", routings, "Routing"),
	("reels", reels, "Batch"),
	("stores", stores, "Bin"),
	("glue", glue, "Glue Batch"),
	("orders", orders, "Sales Order"),
	("trend", trend, "Stock Entry"),
	("gate", gate, "Vehicle Gate Entry"),
	("dispatch", dispatch, "Delivery Trip"),
	("fleet", fleet, "Vehicle"),
	("scrap", scrap, "Production Wastage"),
	("quality", quality, "Quality Inspection"),
	("tools", tools, "Plate and Die"),
	("purchase", purchase, "Purchase Order"),
	("people", people, "Employee"),
)
