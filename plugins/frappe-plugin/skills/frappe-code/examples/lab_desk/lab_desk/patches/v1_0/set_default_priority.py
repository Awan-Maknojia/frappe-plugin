import frappe


def execute():
	request = frappe.qb.DocType("Lab Request")
	(
		frappe.qb.update(request)
		.set(request.priority, "Medium")
		.where(request.priority.isnull() | (request.priority == ""))
	).run()
