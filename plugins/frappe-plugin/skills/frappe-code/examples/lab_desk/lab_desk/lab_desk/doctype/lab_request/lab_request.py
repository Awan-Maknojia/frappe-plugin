# Copyright (c) 2026, Example and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import flt


class OverCollectionError(frappe.ValidationError):
	pass


class LabRequest(Document):
	def validate(self):
		self.validate_items()
		self.calculate_totals()
		self.set_status()

	def on_submit(self):
		self.set_status(update=True)

	def on_cancel(self):
		self.set_status(update=True)

	def validate_items(self):
		for row in self.items:
			if flt(row.qty) <= 0:
				frappe.throw(_("Row #{0}: Quantity must be greater than 0").format(row.idx))
			if flt(row.rate) < 0:
				frappe.throw(_("Row #{0}: Rate cannot be negative").format(row.idx))

	def calculate_totals(self):
		self.total = 0
		for row in self.items:
			row.amount = flt(flt(row.qty) * flt(row.rate), row.precision("amount"))
			self.total += row.amount
		self.total = flt(self.total, self.precision("total"))

	def set_status(self, update=False):
		status = {0: "Draft", 1: "Submitted", 2: "Cancelled"}[self.docstatus]
		if update:
			self.db_set("status", status)
		else:
			self.status = status

	def update_collected_qty(self):
		"""Recalculate from the submitted collections, so submit and cancel use the same code."""
		collected = self.get_collected_qty()
		for row in self.items:
			collected_qty = flt(collected.get(row.name), row.precision("collected_qty"))
			if collected_qty > flt(row.qty, row.precision("collected_qty")):
				frappe.throw(
					_("Row #{0}: Cannot collect {1} of {2}, only {3} were requested").format(
						row.idx, collected_qty, frappe.bold(row.item_name), row.qty
					),
					OverCollectionError,
					title=_("Over Collection"),
				)
			row.db_set("collected_qty", collected_qty, update_modified=False)
		self.set_collection_status()

	def get_collected_qty(self):
		item = frappe.qb.DocType("Lab Sample Collection Item")
		rows = (
			frappe.qb.from_(item)
			.select(item.lab_request_item, item.qty)
			.where((item.docstatus == 1) & item.lab_request_item.isin([row.name for row in self.items]))
			.for_update()  # a plain read could miss a collection submitted a moment ago
		).run(as_dict=True)
		collected = {}
		for row in rows:
			collected[row.lab_request_item] = collected.get(row.lab_request_item, 0) + flt(row.qty)
		return collected

	def set_collection_status(self):
		requested = sum(flt(row.qty) for row in self.items)
		collected = sum(flt(row.collected_qty) for row in self.items)
		per_collected = flt(collected / requested * 100, self.precision("per_collected"))
		status = "Not Collected"
		if collected:
			status = "Fully Collected" if collected >= requested else "Partly Collected"
		self.db_set({"per_collected": per_collected, "collection_status": status}, notify=True)

	@frappe.whitelist(methods=["POST"])
	def mark_completed(self):
		"""Close a submitted request."""
		self.check_permission("submit")
		# Lock the row, then re-read: two managers may click at the same moment.
		status = frappe.db.get_value(self.doctype, self.name, "status", for_update=True)
		if status != "Submitted":
			frappe.throw(_("Only a Submitted request can be completed, this one is {0}").format(_(status)))
		self.db_set("status", "Completed", notify=True)


@frappe.whitelist()
def make_sample_collection(source_name: str, target_doc: Document | str | None = None):
	"""Return an unsaved Lab Sample Collection with what is still to be collected."""

	def set_missing_values(source, target):
		if not target.items:
			frappe.throw(_("All items of {0} have already been collected").format(source.name))

	def set_pending_qty(source, target, source_parent):
		target.qty = flt(source.qty) - flt(source.collected_qty)

	return get_mapped_doc(
		"Lab Request",
		source_name,
		{
			"Lab Request": {
				"doctype": "Lab Sample Collection",
				"field_map": {"name": "lab_request"},
				"field_no_map": ["naming_series", "posting_date"],
				"validation": {"docstatus": ["=", 1]},
			},
			"Lab Request Item": {
				"doctype": "Lab Sample Collection Item",
				"field_map": {"name": "lab_request_item"},
				"condition": lambda row: flt(row.collected_qty) < flt(row.qty),
				"postprocess": set_pending_qty,
			},
		},
		target_doc,
		set_missing_values,
	)


def is_manager(user):
	return user == "Administrator" or bool({"Lab Manager", "System Manager"} & set(frappe.get_roles(user)))


def get_permission_query_conditions(user=None):
	user = user or frappe.session.user
	if is_manager(user):
		return ""
	return f"`tabLab Request`.owner = {frappe.db.escape(user)}"


def has_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if is_manager(user) or doc.is_new():
		return True
	return doc.owner == user
