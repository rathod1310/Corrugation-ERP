frappe.ui.form.on("Job Card", {
	setup(frm) {
		frm.set_query("corr_tool", () => ({ filters: { status: "Active" } }));
	},
	refresh(frm) {
		if (frm.is_new() || frm.doc.docstatus) return;
		frappe.model.with_doctype("Machine Interface Log", () => {
			if (frappe.model.can_create("Machine Interface Log"))
				frm.add_custom_button(__("Send to Machine"), () =>
					frappe.call("corrugation_erp.machine.send_job", { job_card: frm.doc.name }).then(({ message }) => frappe.show_alert(__("Queued as {0}", [message]))));
		});
	},
});
