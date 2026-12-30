frappe.ui.form.on("Purchase Receipt", {
	refresh(frm) {
		if (frm.doc.docstatus === 0) frm.add_custom_button(__("Split Row into Reels"), () => split(frm));
	},
});

// One receipt row per reel, so each reel gets its own ID and weight
function split(frm) {
	const rows = (frm.doc.items || []).filter((d) => d.item_code);
	if (!rows.length) return;
	const d = new frappe.ui.Dialog({
		title: __("Split Row into Reels"),
		fields: [
			{ fieldname: "row", label: __("Row"), fieldtype: "Select", reqd: 1, options: rows.map((r) => ({ value: r.name, label: `${r.idx}: ${r.item_code} (${r.qty})` })), default: rows[0].name },
			{ fieldname: "reels", label: __("Reels: weight, supplier reel no, rack (one reel per line)"), fieldtype: "Small Text", reqd: 1 },
		],
		primary_action_label: __("Split"),
		primary_action(v) {
			const src = locals["Purchase Receipt Item"][v.row];
			const reels = v.reels.split("\n").map((l) => l.split(",").map((x) => x.trim())).filter((r) => flt(r[0]) > 0);
			if (!reels.length) return frappe.msgprint(__("Enter at least one reel weight"));
			const skip = ["name", "idx", "batch_no", "serial_and_batch_bundle", "quality_inspection", "__islocal", "__unsaved", "creation", "modified"];
			reels.forEach((r, i) => {
				let row = src;
				if (i) {
					row = frm.add_child("items");
					Object.keys(src).filter((k) => !skip.includes(k)).forEach((k) => (row[k] = src[k]));
				}
				row.qty = row.received_qty = flt(r[0]);
				row.rejected_qty = 0;
				row.stock_qty = row.qty * flt(row.conversion_factor || 1);
				row.corr_supplier_reel_no = r[1] || "";
				row.corr_location = r[2] || "";
			});
			frm.refresh_field("items");
			frm.dirty();
			frm.cscript.calculate_taxes_and_totals();
			d.hide();
		},
	});
	d.show();
}
