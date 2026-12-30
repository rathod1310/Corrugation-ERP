frappe.query_reports["Reel Stock and FIFO Ageing"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", reqd: 1 },
		
		{ fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item" },
		{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "Link", options: "Warehouse" },
	],
	onload(report) {
		frappe.db.get_single_value("Corrugation Settings", "company").then((c) => c && report.set_filter_value("company", c));
	},
};
