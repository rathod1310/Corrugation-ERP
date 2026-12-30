frappe.ui.form.on("Sales Invoice", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.docstatus || !["We Pay and Recover", "We Bear - Billed Separately"].includes(frm.doc.corr_freight_term)) return;
		frm.add_custom_button(__("Add Freight Recovery"), () =>
			frappe.call("corrugation_erp.trip.add_freight_recovery", { sales_invoice: frm.doc.name }).then(() => frm.reload_doc()));
	},
});
