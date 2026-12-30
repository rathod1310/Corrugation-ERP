from frappe.model.document import Document

from corrugation_erp.utils import evaluate_formula


class BoxStyle(Document):
	def validate(self):
		sample = {"L": 400, "W": 300, "H": 200, "J": 30, "A": 10, "T": 3}
		for field in ("blank_length_formula", "blank_width_formula", "second_length_formula", "second_width_formula"):
			if self.get(field):
				evaluate_formula(self.get(field), sample)
