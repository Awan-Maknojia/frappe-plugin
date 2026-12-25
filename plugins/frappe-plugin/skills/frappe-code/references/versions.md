# v15 and v16 differences

Checked by running on 15.123 and 16.60. Later releases can move, so confirm in the bench's own source.

| | v15 | v16 |
| --- | --- | --- |
| Python | 3.10+ | 3.14 |
| Sum/count in `get_all`/`get_list` | `fields=["count(name) as n"]` | `fields=[{"COUNT": "name", "as": "n"}]`; the string form raises an error |
| Same code for both | `frappe.qb` with `Count`, `Sum` from `frappe.query_builder.functions` | same |
| Test base class | `from frappe.tests.utils import FrappeTestCase` | `from frappe.tests import IntegrationTestCase, UnitTestCase` |
| Am I in a test? | `frappe.flags.in_test` | `frappe.in_test` |
| Change a core DocType's class | `override_doctype_class` (one app wins) | `extend_doctype_class` (several apps can add mixins); the old hook still works |
| Desk address | `/app/...` | `/desk/...`, `/app` redirects |
| Browser tests in core | Cypress | Playwright |

Same in both: `limit_page_length=0` or `limit=0` means all rows. `get_all` and `get_list` without a limit return **all** rows in Python; only the REST API stops at 20. `frappe.db.set_value` on a name that does not exist does nothing and raises nothing.

Always pass `order_by` when the order matters, above all in REST calls: on v16 `/api/resource/<DocType>` without it returned the oldest 20 records, so a user's newest record was missing.

An override must call `super()`:

```python
class CustomSalesOrder(SalesOrder):
	def validate(self):
		super().validate()
		self.validate_credit_note()
```

Prefer `doc_events` when you only add behaviour; override the class only to change existing behaviour.
