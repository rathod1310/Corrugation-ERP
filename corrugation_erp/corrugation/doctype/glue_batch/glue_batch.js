frappe.ui.form.on("Glue Batch", {
	setup(frm) {
		frm.set_query("formulation", () => ({ filters: { docstatus: 1, is_active: 1 } }));
	},
	formulation: fill,
	planned_qty: fill,
});

function fill(frm) {
	if (!frm.doc.formulation || !frm.doc.planned_qty) return;
	frappe.db.get_doc("Glue Formulation", frm.doc.formulation).then((f) => {
		frm.clear_table("items");
		f.ingredients.forEach((d) => {
			const qty = flt((d.qty_per_100_kg * frm.doc.planned_qty) / 100, 3);
			frm.add_child("items", { item_code: d.item_code, planned_qty: qty, actual_qty: qty });
		});
		frm.refresh_field("items");
		if (!frm.doc.actual_qty) frm.set_value("actual_qty", frm.doc.planned_qty);
	});
}
