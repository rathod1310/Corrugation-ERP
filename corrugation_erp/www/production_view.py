import frappe

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/production-view"
		raise frappe.Redirect
	if not frappe.has_permission("Work Order", "read"):
		raise frappe.PermissionError
	context.no_cache = 1
