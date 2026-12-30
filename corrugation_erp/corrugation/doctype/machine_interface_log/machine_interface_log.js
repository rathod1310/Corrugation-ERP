frappe.ui.form.on("Machine Interface Log", {
	refresh(frm) {
		if (frm.doc.status === "Failed")
			frm.add_custom_button(__("Retry"), () => frm.call({ doc: frm.doc, method: "retry" }).then(() => frm.reload_doc()));
	},
});
