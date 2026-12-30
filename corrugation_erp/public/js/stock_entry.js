frappe.ui.form.on("Stock Entry", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.docstatus) return;
		frappe.db.count("FIFO Exception", { filters: { voucher_no: frm.doc.name, status: "Pending" } }).then((n) => {
			if (n) frm.add_custom_button(__("FIFO Exceptions ({0})", [n]), () => frappe.set_route("List", "FIFO Exception", { voucher_no: frm.doc.name }));
		});
	},
});
