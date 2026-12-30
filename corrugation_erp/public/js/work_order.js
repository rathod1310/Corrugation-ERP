frappe.ui.form.on("Work Order", {
	refresh(frm) {
		if (frm.doc.docstatus === 1)
			frm.add_custom_button(__("Production View"), () => window.open("/production-view?work_order=" + encodeURIComponent(frm.doc.name), "_blank"));
	},
});
