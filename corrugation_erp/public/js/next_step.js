// "Next: <document>" on every document of the box flow. Loaded by each form, registered once.
if (!window.corr_next_step) {
	window.corr_next_step = true;
	const FORMS = [
		"Box Specification", "BOM", "Sample Request", "Quotation", "Sales Order", "Production Plan", "Material Request", "Purchase Order", "Purchase Receipt", "Quality Inspection", "Purchase Invoice",
		"Work Order", "Glue Batch", "Stock Entry", "Job Card", "Production Wastage", "Scrap Bale", "Delivery Note", "Delivery Trip", "Sales Invoice",
	];
	const go = (frm, step) => {
		if (step.state !== "create") return frappe.set_route("Form", step.doctype, step.name);
		if (frm.is_dirty()) return frappe.msgprint(__("Save this document first."));
		frappe.call({
			method: "corrugation_erp.next_step.create", type: "POST", args: { doctype: frm.doctype, name: frm.doc.name, key: step.key },
			freeze: true, freeze_message: __("Creating {0}", [step.label]),
		}).then(({ message: m }) => {
			if (!m) return;
			if (m.doc) {
				const [doc] = frappe.model.sync(m.doc);
				frappe.set_route("Form", doc.doctype, doc.name).then(() =>
					frappe.show_alert({ message: __("{0} Then Save.", [frappe.utils.escape_html(m.reason || "")]), indicator: "orange" }, 12));
			} else {
				frappe.set_route("Form", m.doctype, m.name).then(() =>
					m.created && frappe.show_alert({ message: __("{0} created as a draft. Check it, then Submit.", [m.name]), indicator: "green" }, 8));
			}
		});
	};
	const refresh = (frm) => {
		if (frm.is_new() || frm.doc.docstatus === 2) return;
		const { name, modified } = frm.doc;
		frappe.call({ method: "corrugation_erp.next_step.get", type: "GET", args: { doctype: frm.doctype, name } }).then(({ message: steps }) => {
			if (!steps?.length || frm.doc.name !== name || frm.doc.modified !== modified) return;
			const main = steps.find((s) => s.state !== "done") || steps[steps.length - 1];
			steps.forEach((s) => {
				const label = s.state === "create" ? __("Next: {0}", [s.label]) : __("Open {0}: {1}", [s.label, s.name]);
				if (s === main) frm.add_custom_button(label, () => go(frm, s)).removeClass("btn-default").addClass("btn-primary");
				else frm.add_custom_button(label, () => go(frm, s), __("Next Steps"));
			});
		});
	};
	FORMS.forEach((d) => frappe.ui.form.on(d, { refresh }));
}
