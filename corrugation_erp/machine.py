"""Corrugator data exchange. The machine gateway (OPC-UA / Modbus / OEM software) calls these REST methods with an API key;
the protocol between gateway and PLC depends on the machine and is outside this app."""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, now_datetime


@frappe.whitelist(methods=["POST"])
def send_job(job_card):
	"""Queue the job parameters for the machine."""
	frappe.has_permission("Machine Interface Log", "create", throw=True)
	jc = frappe.get_doc("Job Card", job_card)
	jc.check_permission("read")
	spec_name = frappe.db.get_value("Work Order", jc.work_order, "corr_box_specification")
	payload = {"job_card": jc.name, "work_order": jc.work_order, "operation": jc.operation, "qty": jc.for_quantity}
	if spec_name:
		spec = frappe.get_doc("Box Specification", spec_name)
		payload.update(
			deckle_mm=spec.deckle_mm, sheet_length_mm=spec.blank_length_mm, sheet_width_mm=spec.blank_width_mm, ups=spec.ups, ply=spec.ply,
			papers=[{"position": d.position, "item": d.paper_item, "gsm": d.gsm, "flute": d.flute} for d in spec.layers],
		)
	log = frappe.get_doc({
		"doctype": "Machine Interface Log", "message_id": f"OUT-{frappe.generate_hash(length=12)}", "direction": "ERP to Machine",
		"workstation": jc.workstation, "job_card": jc.name, "status": "Queued", "payload": json.dumps(payload, indent=1),
	}).insert()
	return log.message_id


@frappe.whitelist()
def pull_queue(workstation):
	"""Jobs waiting for this machine, oldest first."""
	return frappe.get_list(
		"Machine Interface Log", {"workstation": workstation, "direction": "ERP to Machine", "status": "Queued"},
		["message_id", "job_card", "payload"], order_by="creation asc",
	)


@frappe.whitelist(methods=["POST"])
def acknowledge(message_id):
	log = frappe.get_doc("Machine Interface Log", {"message_id": message_id, "direction": "ERP to Machine"})
	log.check_permission("write")
	log.db_set({"status": "Acknowledged", "processed_on": now_datetime()})


@frappe.whitelist(methods=["POST"])
def receive(message_id, workstation, job_card, payload):
	"""Production from the machine. Re-sending the same message_id never counts output twice.

	payload: {"from_time", "to_time", "good_qty", "speed_mpm", "length_m", "downtime_min", "reels": []}"""
	existing = frappe.db.get_value("Machine Interface Log", {"message_id": message_id}, ["name", "status"], as_dict=True)
	if existing:
		return {"log": existing.name, "status": existing.status, "duplicate": True}
	log = frappe.get_doc({
		"doctype": "Machine Interface Log", "message_id": message_id, "direction": "Machine to ERP", "workstation": workstation,
		"job_card": job_card if frappe.db.exists("Job Card", job_card) else None, "status": "Queued",
		"payload": payload if isinstance(payload, str) else json.dumps(payload, indent=1),
	}).insert()
	process_log(log)
	return {"log": log.name, "status": log.status, "duplicate": False}


def process_log(log):
	log.retry_count = cint(log.retry_count) + 1
	frappe.db.savepoint("machine_log")
	try:
		if not log.job_card:
			frappe.throw(_("Unknown Job Card"))
		data = json.loads(log.payload)
		jc = frappe.get_doc("Job Card", log.job_card)
		if jc.docstatus != 0:
			frappe.throw(_("Job Card {0} is already closed").format(jc.name))
		if jc.workstation != log.workstation:
			frappe.throw(_("Job Card {0} is not planned on {1}").format(jc.name, log.workstation))
		if flt(data.get("good_qty")) <= 0:
			frappe.throw(_("Good quantity is missing"))
		jc.append("time_logs", {"from_time": get_datetime(data["from_time"]), "to_time": get_datetime(data["to_time"]), "completed_qty": flt(data["good_qty"])})
		jc.flags.ignore_permissions = True
		jc.save()
		log.update({"status": "Processed", "error": None, "processed_on": now_datetime()})
	except Exception as e:
		frappe.db.rollback(save_point="machine_log")
		frappe.clear_messages()
		log.update({"status": "Failed", "error": str(e) or type(e).__name__})
	log.save(ignore_permissions=True)
