# Server patterns

## Which event

| Action | Order |
| --- | --- |
| Insert | `before_insert`, naming, `before_validate`, `validate`, `before_save`, `after_insert`, `on_update`, `on_change` |
| Save | `before_validate`, `validate`, `before_save`, `on_update`, `on_change` |
| Submit | `before_validate`, `validate`, `before_submit`, `on_update`, `on_submit`, `on_change` |
| Cancel | `before_cancel`, `on_cancel`, `on_change` |
| Edit after submit | `before_update_after_submit`, `on_update_after_submit`, `on_change` (no `validate`) |

- Check and calculate: `validate`. Change other documents: `on_submit`, and undo it in `on_cancel`.
- Old value: `self.has_value_changed("field")`, `self.get_doc_before_save()`.

## Two people at the same moment

Opening the same form twice is handled: the second save gets `TimestampMismatchError`. A button method is not handled, because both clicks read the old status. Lock first:

```python
@frappe.whitelist(methods=["POST"])
def mark_completed(self):
	self.check_permission("submit")
	status = frappe.db.get_value(self.doctype, self.name, "status", for_update=True)
	if status != "Submitted":
		frappe.throw(_("Only a Submitted request can be completed, this one is {0}").format(_(status)))
	self.db_set("status", "Completed", notify=True)
```

Counters: change the number in the database, not in Python.

```python
item = frappe.qb.DocType("Item Counter")
frappe.qb.update(item).set(item.used, item.used + 1).where(item.name == name).run()
```

`naming_series` locks one row in `tabSeries` until the request ends, so everybody who creates that document waits in line. Keep `validate` and `on_submit` short. If the number has no meaning to people, use random (`hash`) naming.

## Endpoint

```python
@frappe.whitelist()
def get_open_requests(customer: str, limit: int = 20) -> list[dict]:
	return frappe.get_list(  # applies the user's permissions
		"Lab Request",
		filters={"customer": customer, "status": "Submitted"},
		fields=["name", "title", "total"],
		order_by="creation desc",
		limit=min(limit, 100),
	)
```

For guests: `allow_guest=True` together with `@rate_limit(limit=..., seconds=...)` from `frappe.rate_limiter`, and return only what a stranger may see.

## Link search

```python
@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def customer_query(doctype, txt, searchfield, start, page_len, filters):
	return frappe.get_list(
		"Customer",
		filters={"disabled": 0},
		or_filters={"name": ("like", f"%{txt}%"), "customer_name": ("like", f"%{txt}%")},
		fields=["name", "customer_name"],
		limit_start=start,
		limit_page_length=page_len,
		as_list=True,
	)
```

The decorator cleans `searchfield`, `start` and `page_len`. It does **not** make `txt` safe for SQL text.

## Permissions per owner

See `get_permission_query_conditions` and `has_permission` in `examples/lab_desk`. The first returns SQL text: every value goes through `frappe.db.escape`. The second must return `True` or `False` on every path.

## Report

See `examples/lab_desk/.../lab_request_summary`: `execute` returns `get_columns(), get_data(filters)`, columns are dicts, data comes from `frappe.qb`. A Script Report ignores `permission_query_conditions` (it only applies User Permissions to link columns), so restrict its roles or filter the rows yourself.

## Patch

One function `execute()`, safe to run twice, using set-based `frappe.qb.update`. Put it under `[post_model_sync]` if it uses new fields and under `[pre_model_sync]` if it needs the old schema. In `[pre_model_sync]`, call `frappe.reload_doc` for any DocType it needs in its new form.

## Background job

```python
frappe.enqueue(
	"my_app.sync.push_invoice",
	queue="long",
	job_id=f"push_invoice::{self.name}",
	deduplicate=True,
	enqueue_after_commit=True,
	invoice=self.name,
)
```

Pass names, not documents. The job may run twice: check whether the work is already done. On failure use `frappe.log_error(title=..., reference_doctype=..., reference_name=...)` and raise.
