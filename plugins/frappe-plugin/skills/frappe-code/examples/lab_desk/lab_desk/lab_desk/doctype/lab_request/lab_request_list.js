// Copyright (c) 2026, Example and contributors
// For license information, please see license.txt

frappe.listview_settings["Lab Request"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		const colors = {
			Draft: "red",
			Submitted: "blue",
			Completed: "green",
			Cancelled: "gray",
		};
		return [__(doc.status), colors[doc.status], `status,=,${doc.status}`];
	},
};
