app_name = "corrugation_erp"
app_title = "Corrugation ERP"
app_publisher = "SKYDOT"
app_description = "Corrugated box manufacturing for ERPNext"
app_email = "hello@example.com"
app_license = "mit"
required_apps = ["erpnext", "hrms", "india_compliance"]

after_install = "corrugation_erp.install.after_install"
after_migrate = "corrugation_erp.install.after_migrate"

_next = "public/js/next_step.js"  # the "Next" button; the list of forms is next_step.FLOW

doctype_js = {
	**{d: [_next] for d in (
		"Box Specification", "BOM", "Sample Request", "Quotation", "Sales Order", "Production Plan", "Material Request", "Purchase Order", "Quality Inspection", "Purchase Invoice",
		"Glue Batch", "Production Wastage", "Scrap Bale", "Delivery Note",
	)},
	"Stock Entry": ["public/js/stock_entry.js", _next],
	"Purchase Receipt": ["public/js/purchase_receipt.js", _next],
	"Delivery Trip": ["public/js/delivery_trip.js", _next],
	"Sales Invoice": ["public/js/sales_invoice.js", _next],
	"Job Card": ["public/js/job_card.js", _next],
	"Work Order": ["public/js/work_order.js", _next],
}

doc_events = {
	"Item": {"validate": "corrugation_erp.events.validate_item"},
	"Stock Settings": {"validate": "corrugation_erp.events.validate_stock_settings"},
	"Purchase Receipt": {"on_submit": "corrugation_erp.events.purchase_receipt_submit"},
	"Stock Entry": {"on_update": "corrugation_erp.events.fifo_on_update", "before_submit": "corrugation_erp.events.fifo_before_submit", "on_submit": "corrugation_erp.events.stock_entry_submit"},
	"Sales Order": {"validate": "corrugation_erp.events.sales_order_validate", "before_submit": "corrugation_erp.events.sales_order_before_submit"},
	"Delivery Note": {
		"validate": "corrugation_erp.events.delivery_note_validate",
		"on_update": "corrugation_erp.events.fifo_on_update",
		"before_submit": "corrugation_erp.events.delivery_note_before_submit",
	},
	"Work Order": {"validate": "corrugation_erp.events.work_order_validate"},
	"Job Card": {"on_submit": "corrugation_erp.events.job_card_submit", "on_cancel": "corrugation_erp.events.job_card_cancel"},
	"Purchase Invoice": {"before_submit": "corrugation_erp.events.purchase_invoice_before_submit"},
	"Delivery Trip": {
		"validate": "corrugation_erp.trip.validate",
		"before_submit": "corrugation_erp.trip.before_submit",
		"before_update_after_submit": "corrugation_erp.trip.before_update_after_submit",
		"on_submit": "corrugation_erp.trip.on_change",
		"on_update_after_submit": "corrugation_erp.trip.on_change",
		"on_cancel": "corrugation_erp.trip.on_cancel",
	},
}
