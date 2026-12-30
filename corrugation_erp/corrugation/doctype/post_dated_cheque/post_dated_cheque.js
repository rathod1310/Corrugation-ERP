frappe.ui.form.on("Post Dated Cheque", {
	setup(frm) {
		frm.set_query("bank_account", () => ({ filters: { company: frm.doc.company, account_type: "Bank", is_group: 0 } }));
	},
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		const ask = (label, method, field) =>
			frm.add_custom_button(label, () =>
				frappe.prompt([field], (v) => frm.call({ doc: frm.doc, method, args: v, freeze: true }).then(() => frm.reload_doc()), label));
		const date = { fieldname: "date", label: __("Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() };
		if (["Pending", "Bounced"].includes(frm.doc.status)) ask(__("Deposit"), "deposit", date);
		if (frm.doc.status === "Deposited") {
			ask(__("Realised"), "realise", date);
			ask(__("Bounced"), "bounce", { fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 });
		}
	},
});
