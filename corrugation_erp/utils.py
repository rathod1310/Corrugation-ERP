import ast
import operator

import frappe
from frappe import _
from frappe.utils import flt

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def settings():
	return frappe.get_cached_doc("Corrugation Settings")


def applies(doc):
	"""Every rule in this app is limited to the company chosen in Corrugation Settings."""
	company = settings().company
	return bool(company) and doc.get("company") == company


def evaluate_formula(formula, variables):
	"""Arithmetic only: numbers, the given variables, + - * / and brackets."""

	def walk(node):
		if isinstance(node, ast.Expression):
			return walk(node.body)
		if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
			return node.value
		if isinstance(node, ast.Name) and node.id in variables:
			return variables[node.id]
		if isinstance(node, ast.BinOp) and type(node.op) in OPS:
			return OPS[type(node.op)](walk(node.left), walk(node.right))
		if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
			return -walk(node.operand)
		raise ValueError

	try:
		return flt(walk(ast.parse(formula.strip(), mode="eval")), 2)
	except (ValueError, SyntaxError, ZeroDivisionError):
		frappe.throw(_("Invalid blank size formula: {0}").format(frappe.bold(formula)))


def make_stock_entry(purpose, company, items, posting_date=None, remarks=None, **kwargs):
	se = frappe.new_doc("Stock Entry")
	se.update({"purpose": purpose, "stock_entry_type": purpose, "company": company, "remarks": remarks, **kwargs})
	if posting_date:
		se.set_posting_time = 1
		se.posting_date = posting_date
	for row in items:
		se.append("items", row)
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()
	return se.name


def cancel_linked(doctype, name):
	if name and frappe.db.get_value(doctype, name, "docstatus") == 1:
		linked = frappe.get_doc(doctype, name)
		linked.flags.ignore_permissions = True
		linked.cancel()


def oldest_layer_rate(item_code):
	"""Actual cost of the oldest reel / lot still in stock; None when nothing is in stock."""
	warehouse = settings().reel_warehouse
	batch = next(iter(stock_batches(item_code, warehouse)), None) if warehouse else None
	return batch_rate(batch.batch_no) if batch else None


def batch_rate(batch_no):
	row = frappe.db.sql(
		"""select sum(e.stock_value_difference) / nullif(sum(e.qty), 0)
		from `tabSerial and Batch Entry` e
		join `tabSerial and Batch Bundle` b on b.name = e.parent
		where e.batch_no = %s and b.docstatus = 1 and b.is_cancelled = 0
			and b.type_of_transaction = 'Inward'""",
		batch_no,
	)
	return flt(row[0][0]) if row and row[0][0] else None


def stock_batches(item_code, warehouse):
	"""Batches in stock, oldest inward date first."""
	from erpnext.stock.doctype.batch.batch import get_batch_qty

	out = []
	for row in get_batch_qty(item_code=item_code, warehouse=warehouse) or []:
		if flt(row.get("qty")) <= 0.001:
			continue
		info = frappe.db.get_value(
			"Batch",
			row.get("batch_no"),
			["name as batch_no", "manufacturing_date", "corr_inward_date", "creation", "corr_quality_status", "corr_reserved_sales_order"],
			as_dict=True,
		)
		info.qty = flt(row.get("qty"))
		info.inward = frappe.utils.getdate(info.corr_inward_date or info.manufacturing_date or info.creation)
		out.append(info)
	return sorted(out, key=lambda b: (b.inward, b.creation))


def paper_rate(item_code):
	s = settings()
	if s.rate_basis == "Oldest FIFO Layer":
		rate = oldest_layer_rate(item_code)
		if rate:
			return rate
	return latest_purchase_rate(item_code)


def latest_purchase_rate(item_code):
	"""Latest purchase price: last submitted receipt, else last PO, else item standard rate. Never an average."""
	for parent, child in (("Purchase Receipt", "Purchase Receipt Item"), ("Purchase Order", "Purchase Order Item")):
		row = frappe.db.sql(
			f"""select c.base_net_rate / ifnull(nullif(c.conversion_factor, 0), 1)
			from `tab{child}` c join `tab{parent}` p on p.name = c.parent
			where c.item_code = %s and p.docstatus = 1 and p.company = %s and c.base_net_rate > 0
			order by p.{'posting_date' if parent == 'Purchase Receipt' else 'transaction_date'} desc, p.creation desc
			limit 1""",
			(item_code, settings().company),
		)
		if row:
			return flt(row[0][0])
	return flt(frappe.db.get_value("Item", item_code, "standard_rate"))
