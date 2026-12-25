# Client patterns

- One `frappe.ui.form.on("DocType", {...})` per DocType, one for each child DocType. Use the `frm` argument, never `cur_frm`.
- `setup`: `frm.set_query`. `refresh`: buttons and what is visible. Field name: react to a change.
- Child events receive `(frm, cdt, cdn)`; read the row with `locals[cdt][cdn]`, change it with `frappe.model.set_value`. Also handle `<table>_remove`, or the total stays wrong after a row is deleted.
- Show a button only if the server would accept it (docstatus, status, permission). The server still checks.
- `freeze: true` on calls that change data, so nobody clicks twice. This is comfort; the lock on the server is the protection.
- Prefer properties in the DocType (`fetch_from`, `depends_on`, `mandatory_depends_on`, `read_only_depends_on`) to script.
- For a DocType of another app, use `doctype_js` in `hooks.py`.

```js
frappe.ui.form.on("Lab Request", {
	setup(frm) {
		frm.set_query("customer", () => ({ filters: { disabled: 0 } }));
	},
	refresh(frm) {
		if (frm.doc.docstatus === 1 && frm.doc.status === "Submitted") {
			frm.add_custom_button(__("Mark Completed"), () => {
				frm.call({ method: "mark_completed", doc: frm.doc, freeze: true }).then(() =>
					frm.reload_doc()
				);
			});
		}
	},
});
```

A submittable DocType with its own `status` needs `<doctype>_list.js` with `get_indicator`; without it the badge says "Submitted" while the status field says "Completed".

```js
frappe.listview_settings["Lab Request"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		const colors = { Draft: "red", Submitted: "blue", Completed: "green", Cancelled: "gray" };
		return [__(doc.status), colors[doc.status], `status,=,${doc.status}`];
	},
};
```

## Looks right

- Fill two columns evenly; put the fields people type first and calculated ones last.
- 4 to 6 columns with `in_list_view` in a child table. Money, numbers and dates use their own field type so they align and format.
- Use the desk's own dialogs, indicators and CSS variables, not own colours, so dark mode works.
- Try an empty form, a very long title, 0 rows, 50 rows and a phone width of 390px.
