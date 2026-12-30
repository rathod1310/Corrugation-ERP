frappe.query_reports["Production Wastage Analysis"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", reqd: 1 },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -3) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Reason", "Stage", "Machine", "Scrap Type", "Shift", "Product", "Order", "Month"], default: "Reason" },
	],
	onload(report) {
		frappe.db.get_single_value("Corrugation Settings", "company").then((c) => c && report.set_filter_value("company", c));
	},
};
