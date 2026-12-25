# Copyright (c) 2026, Example and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class LabSampleCollection(Document):
	def validate(self):
		self.validate_lab_request()
		self.validate_items()

	def on_submit(self):
		self.update_lab_request()

	def on_cancel(self):
		self.update_lab_request()

	def validate_lab_request(self):
		if frappe.db.get_value("Lab Request", self.lab_request, "docstatus") != 1:
			frappe.throw(_("Lab Request {0} must be submitted").format(self.lab_request))

	def validate_items(self):
		request_items = frappe.get_all(
			"Lab Request Item", filters={"parent": self.lab_request}, fields=["name", "item_name"]
		)
		item_names = {row.name: row.item_name for row in request_items}
		for row in self.items:
			if row.lab_request_item not in item_names:
				frappe.throw(
					_("Row #{0}: Item does not belong to Lab Request {1}").format(row.idx, self.lab_request)
				)
			if flt(row.qty) <= 0:
				frappe.throw(_("Row #{0}: Quantity must be greater than 0").format(row.idx))
			row.item_name = item_names[row.lab_request_item]

	def update_lab_request(self):
		frappe.get_doc("Lab Request", self.lab_request, for_update=True).update_collected_qty()
