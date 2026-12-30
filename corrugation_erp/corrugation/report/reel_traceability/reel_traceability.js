frappe.query_reports["Reel Traceability"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", reqd: 1 },
		
		{ fieldname: "batch_no", label: __("Reel"), fieldtype: "Link", options: "Batch" },
		{ fieldname: "work_order", label: __("Work Order"), fieldtype: "Link", options: "Work Order" },
		{ fieldname: "fg_batch", label: __("Box Batch"), fieldtype: "Link", options: "Batch" },
	],
	onload(report) {
		frappe.db.get_single_value("Corrugation Settings", "company").then((c) => c && report.set_filter_value("company", c));
	},
};
