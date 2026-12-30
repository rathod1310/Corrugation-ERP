frappe.ui.form.on("FIFO Exception", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.status !== "Pending") return;
		const decide = (status) =>
			frappe.prompt(
				[
					{ fieldname: "reason_code", label: __("Reason"), fieldtype: "Select", options: frm.fields_dict.reason_code.df.options, default: frm.doc.reason_code, reqd: status === "Approved" },
					{ fieldname: "remarks", label: __("Remarks"), fieldtype: "Small Text", default: frm.doc.remarks },
				],
				(v) => frm.call({ doc: frm.doc, method: "decide", args: { status, ...v } }).then(() => frm.reload_doc()),
				__(status)
			);
		frm.add_custom_button(__("Approve"), () => decide("Approved")).addClass("btn-primary");
		frm.add_custom_button(__("Reject"), () => decide("Rejected"));
	},
});
