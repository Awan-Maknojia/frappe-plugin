from frappe import _


def get_data():
	return {
		"fieldname": "lab_request",
		"transactions": [{"label": _("Collection"), "items": ["Lab Sample Collection"]}],
	}
