// Copyright (c) 2026, Example and contributors
// For license information, please see license.txt

frappe.ui.form.on("Lab Sample Collection", {
	setup(frm) {
		frm.set_query("lab_request", () => ({
			filters: { docstatus: 1, per_collected: ["<", 100] },
		}));
	},
});
