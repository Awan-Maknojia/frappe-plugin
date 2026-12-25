// Copyright (c) 2026, Example and contributors
// For license information, please see license.txt

frappe.ui.form.on("Lab Request", {
	setup(frm) {
		// The "+" under Connections must do the same as the Create button
		frm.custom_make_buttons = { "Lab Sample Collection": "Sample Collection" };
	},
	refresh(frm) {
		if (frm.doc.docstatus === 1 && frm.doc.status === "Submitted" && frm.perm[0]?.submit) {
			frm.add_custom_button(__("Mark Completed"), () => {
				frm.call({ method: "mark_completed", doc: frm.doc, freeze: true }).then(() =>
					frm.reload_doc()
				);
			});
		}
		if (
			frm.doc.docstatus === 1 &&
			flt(frm.doc.per_collected) < 100 &&
			frappe.model.can_create("Lab Sample Collection")
		) {
			frm.add_custom_button(
				__("Sample Collection"),
				() => {
					frappe.model.open_mapped_doc({
						method: "lab_desk.lab_desk.doctype.lab_request.lab_request.make_sample_collection",
						frm,
					});
				},
				__("Create")
			);
			frm.page.set_inner_btn_group_as_primary(__("Create"));
		}
	},
});

frappe.ui.form.on("Lab Request Item", {
	qty: set_amount,
	rate: set_amount,
	items_remove: set_total,
});

function set_amount(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model
		.set_value(cdt, cdn, "amount", flt(flt(row.qty) * flt(row.rate), precision("amount", row)))
		.then(() => set_total(frm));
}

function set_total(frm) {
	frm.set_value(
		"total",
		frm.doc.items.reduce((total, row) => total + flt(row.amount), 0)
	);
}
