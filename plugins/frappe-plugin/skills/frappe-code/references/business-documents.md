# Business documents, the ERPNext and HRMS way

From reading the source of Frappe, ERPNext and HRMS on v15 and v16. Paths are inside `apps/`; open them in the user's bench, because names and arguments move between releases.

## Choose the base class

| Your document | Extend | Look at |
| --- | --- | --- |
| Master, settings, simple record | `Document` | `hrms/hr/doctype/leave_type` |
| Tree (groups and children) | `NestedSet` | `erpnext/setup/doctype/territory` |
| Changes another document's progress | `StatusUpdater` | `erpnext/controllers/status_updater.py` |
| Posts to accounts | `AccountsController` | `hrms/hr/doctype/expense_claim` |
| Moves stock | `StockController` | `erpnext/stock/doctype/stock_entry` |
| Selling or buying with taxes | `SellingController`, `BuyingController` | `erpnext/stock/doctype/delivery_note` |

Most DocTypes extend plain `Document`. Use a controller only when the document really does what the controller is for: it brings many required fields. With a controller, `validate`, `on_submit` and `on_cancel` call `super()`.

## Shape of a controller file

1. Imports: standard library, frappe, erpnext, own app.
2. Small named errors: `class OverlapError(frappe.ValidationError): pass`. Tests and callers can then catch exactly that one.
3. The class: events first, in the order they happen, then the methods they call. Prefixes used everywhere: `validate_`, `set_`, `get_`, `update_`, `calculate_`, `make_`/`create_`. The typical method is about 11 lines.
4. Module functions below the class: mappers (`make_sales_invoice`), whitelisted helpers, shared queries.

Leave the `# begin: auto-generated types` block alone; Frappe writes it.

Messages: `frappe.throw(_("Row #{0}: ...").format(...), OverlapError, title=_("Overlap"))`. Highlight a value with `frappe.bold`, link a document with `get_link_to_form`.

## One document makes the next ("Create >")

Working code: `make_sample_collection` in `examples/lab_desk/.../lab_request.py`, and its button in `lab_request.js`.

- Server: whitelisted `make_<target>(source_name, target_doc=None)` that returns `get_mapped_doc(...)`. It returns an **unsaved** document; the person checks it and saves.
- `validation: {"docstatus": ["=", 1]}` on the parent, so a draft cannot be continued.
- On each row: `field_map` keeps the link to the source row (`"name": "so_detail"`), `condition` leaves out finished rows, `postprocess` sets the **remaining** quantity.
- Nothing left: throw a clear message instead of opening an empty form.
- `get_mapped_doc` checks read on the source and create on the target. Do not pass `ignore_permissions`.
- Fields that must not travel (status, percentages) are `no_copy` in the DocType, or in `field_no_map`. Fields with the same name are copied without asking: a source `naming_series` would be copied too.
- Client: `frappe.model.open_mapped_doc({ method, frm })` in `frm.add_custom_button(__("Sales Invoice"), fn, __("Create"))`, shown only when something is left and `frappe.model.can_create(...)`.
- Add `<doctype>_dashboard.py` so both documents show up under Connections, and set `frm.custom_make_buttons = { "Sales Invoice": "Sales Invoice" }` (target DocType: button label) in `setup`. Without it the "+" there opens an empty form instead of the filled one.

## Partly delivered, fully billed

The source shows progress as `per_delivered` (Percent) and `delivery_status`; each source row holds `delivered_qty`.

- **Recalculate from submitted rows; never add or subtract.** The same method then serves submit and cancel, and running it twice is harmless.
- Update the source in `on_submit` and `on_cancel`, never in `validate`: a draft counts for nothing.
- Lock the source document first, and read the rows with `for_update` as well. Otherwise two people submitting together both see the old total, and more is delivered than was ordered.
  On MariaDB 11.8 the second person gets `QueryDeadlockError` and has to try again; the numbers stay right. (Tested: 8 at once, one wins. Not tested on older MariaDB.)
- Too much: throw a named error that says row, wanted and allowed.
- Inside ERPNext documents, do not write this yourself. Fill `self.status_updater` (see `DeliveryNote.__init__`) and call `self.update_prevdoc_status()`; it also handles the allowed excess percentage.

## Ledgers

GL Entry, Stock Ledger Entry and Leave Ledger Entry are history: a document adds rows on submit, and cancel reverses them. Balance is always the sum of the ledger, never a stored number that is edited.

- Accounts: build rows with `self.get_gl_dict({...})` and pass them to `make_gl_entries` from `erpnext.accounts.general_ledger`. Debit must equal credit. On cancel, reverse through the same module. Never insert or delete a GL Entry yourself.
- Stock: `self.get_sl_entries(...)` and `self.make_sl_entries(...)`. Update the source document's quantities before the stock ledger, as Delivery Note does.
- Leave: `create_leave_ledger_entry(self, args, submit)` in `hrms/hr/doctype/leave_ledger_entry`.
- In `on_cancel` set `self.ignore_linked_doctypes = ("GL Entry", "Stock Ledger Entry", ...)`, or your own ledger rows block the cancel.
- A new DocType that posts to accounts also needs the ERPNext hooks `accounting_dimension_doctypes` and `period_closing_doctypes`, as in `hrms/hooks.py`.

## Money and quantities

- `flt(value, self.precision("amount"))`, and compare rounded with rounded.
- Keep both the document currency and the company currency (`base_` fields) when a document can be in a foreign currency.
- Dates from the browser are text: use `getdate()` before comparing.
- Settings: `frappe.db.get_single_value`. Masters that rarely change: `frappe.get_cached_value`.

## Adding to ERPNext from another app

HRMS is the model: it changes ERPNext without editing it.

- `doc_events` for extra behaviour, functions grouped in `<app>/overrides/<doctype>.py`
- `override_doctype_class` (v15) or `extend_doctype_class` (v16) only to change existing behaviour, always with `super()`
- Custom fields through `create_custom_fields` in `after_install`, removed in `before_uninstall`
- Per-country behaviour: `@erpnext.allow_regional` with the `regional_overrides` hook

## Tests

ERPNext tests build documents with small functions that have defaults, such as `make_sales_order(**args)` in `test_sales_order.py`. Import and reuse them. v16 uses `ERPNextTestSuite` (`erpnext/tests/utils.py`) and `HRMSTestSuite`; v15 uses `FrappeTestCase`. Always test: partly done, fully done, too much, cancel gives it back, a draft source is refused, a role without the right is refused.

## Do not copy these old habits

The source is large and partly old. Do not take over: `cur_frm`, `frappe.db.sql` with text built in Python, whitelisted functions without type hints (more than half in ERPNext), messages without `__()`, `frappe.db.commit()`. When two places differ, follow the newer one.
