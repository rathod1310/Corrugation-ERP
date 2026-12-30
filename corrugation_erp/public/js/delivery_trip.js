frappe.ui.form.on("Delivery Trip", {
	refresh(frm) {
		if (frm.doc.docstatus === 1 && frm.doc.corr_ownership === "Hired")
			frm.add_custom_button(__("Transporter Bill"), () => frappe.model.open_mapped_doc({ method: "corrugation_erp.trip.make_transporter_bill", frm }), __("Create"));
	},
});
