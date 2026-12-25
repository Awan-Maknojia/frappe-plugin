# Copyright (c) 2026, Example and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.query_builder.functions import Count, Sum


def execute(filters: dict | None = None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns() -> list[dict]:
	return [
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 160},
		{"label": _("Requests"), "fieldname": "requests", "fieldtype": "Int", "width": 120},
		{"label": _("Total"), "fieldname": "total", "fieldtype": "Currency", "width": 160},
	]


def get_data(filters) -> list[dict]:
	request = frappe.qb.DocType("Lab Request")
	query = (
		frappe.qb.from_(request)
		.select(request.status, Count(request.name).as_("requests"), Sum(request.total).as_("total"))
		.groupby(request.status)
		.orderby(request.status)
	)
	if filters.from_date:
		query = query.where(request.posting_date >= filters.from_date)
	if filters.to_date:
		query = query.where(request.posting_date <= filters.to_date)
	return query.run(as_dict=True)
