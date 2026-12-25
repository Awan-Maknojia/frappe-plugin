---
name: frappe-code
description: Write or change Frappe Framework / ERPNext / HRMS code so it reads like the Frappe codebase itself - DocTypes, controllers, client scripts, whitelisted methods, permissions, hooks, overrides, reports, patches, background jobs - on v15 and v16. Use for any code task inside a bench or a custom Frappe app, and for reviewing such code.
license: MIT
---

# Writing Frappe code like Frappe

## 1. Look before writing

1. Find the bench (the folder with `apps/`, `sites/`, `env/`) and the version: `grep __version__ apps/frappe/frappe/__init__.py`. v15 and v16 differ in ways that break code: read [references/versions.md](references/versions.md).
2. Find how Frappe already does it. Search `apps/frappe` and `apps/erpnext` **of this bench** for the nearest feature and copy its structure. Check every framework function you call against that source; do not trust memory for names or arguments.
3. Read the neighbouring files in the app being changed and keep its habits (names, folders, how overrides are organised).
4. Never edit `apps/frappe`, `apps/erpnext`, `apps/hrms` or other upstream apps. Extend them from the custom app: hooks, `doc_events`, class override, `doctype_js`, custom fields as fixtures or patches.
5. Never run code, migrations or tests against a site with real data. Ask which site is safe, or create a throwaway one.

6. For anything like an ERPNext or HRMS transaction (submit, "Create >" buttons, partly delivered or billed, stock, accounts, leave), read [references/business-documents.md](references/business-documents.md) first.
7. Say in one or two lines who will use it and what they want to get done, and which existing DocType you are following. If that is unclear, ask before writing.

`examples/lab_desk/` is a small complete app that follows every rule here and passes the unit, browser and 1000-user tests on v15 and v16. Use it as the pattern for a submittable DocType with a child table, a second document made from the first with partly and fully collected tracking, per-owner permissions, a button, a report and a patch.

## 2. Style

- Tabs, double quotes, 110 columns, imports sorted: `ruff check --select I --fix` and `ruff format`, with the app's own `pyproject.toml`. JS: the app's prettier/eslint through `pre-commit`.
- File header: copyright line and license line, as in the neighbours.
- `validate()` is a table of contents: it only calls small methods named for what they do (`validate_items`, `calculate_totals`, `set_status`).
- Return early instead of nesting. Comments explain why, never what. No docstring that repeats the function name.
- Every text a person can read goes through `_("... {0}").format(x)` in Python and `__("... {0}", [x])` in JS. Never put an f-string or `${}` inside.
- Errors say which row and what to do: `_("Row #{0}: Quantity must be greater than 0").format(row.idx)`.
- Commits: `fix(module): what changed`, types from the app's commitlint config.

## 3. Rules that prevent real bugs

- **The server decides.** Recalculate totals and status in `validate`; the client copy is only for comfort. Never trust an amount, status or owner that came from the browser.
- **Permissions.** `frappe.get_all`, `frappe.db.*` and `frappe.qb` skip them; `frappe.get_list` and `doc.check_permission()` apply them. A whitelisted function must check before it reads or writes. `ignore_permissions=True` needs a reason you can state.
- A list rule (`permission_query_conditions`) and a document rule (`has_permission`) always come as a pair. With only one, the record is hidden in the list and still opens by URL.
- **Whitelisted functions**: type hints on every argument (Frappe validates them), `methods=["POST"]` if anything changes. A GET request is rolled back.
- **SQL**: `frappe.get_all` first, `frappe.qb` for joins and sums, `frappe.db.sql` with `%(name)s` last. Never build SQL text from input, and that includes `txt` in link queries.
- **No `frappe.db.commit()`** in controllers, hooks or endpoints: it saves half of a failed action. Frappe commits when the request or job succeeds.
- **Two people at once**: read with `for_update=True` before "check, then change" (see [references/server.md](references/server.md)). For "only one of these may exist", use a unique index as well as a check.
- After save, change a field with `self.db_set(...)`. Never call `self.save()` in `validate` or `on_update`.
- Catch only the exception you expect. Never `except: pass`.
- No query inside a loop over rows that can grow: fetch once into a dict.
- Slow work and calls to other systems go to `frappe.enqueue(..., enqueue_after_commit=True)`, never into `validate`.

## 4. What a finished feature contains

- [ ] DocType JSON, controller, client script, `<doctype>_list.js`, `test_<doctype>.py`
- [ ] Everything `on_submit` does to other documents is undone in `on_cancel`
- [ ] Permissions per role, tried as each role
- [ ] Section and table do not repeat the same heading; the list badge matches the `status` field
- [ ] A patch if existing records need a value (safe to run twice), listed in `patches.txt`
- [ ] After editing DocType JSON by hand: `modified` moved forward, or `bench migrate` may skip the file

Details: [references/business-documents.md](references/business-documents.md), [references/server.md](references/server.md), [references/client.md](references/client.md).

## 5. Check

Run on the files you changed, then fix ERRORs, and read each WARN and INFO:

    python3 <this skill>/scripts/check_frappe.py apps/<app>/<path>

It also flags old code. Report old problems; do not fix them unasked.

Then **always** test it as the person who will use it, with the `frappe-test` skill: each role does its real task in the browser, from the first click to the finished document, including one mistake and one thing that role must not do. Look at the screenshots. The feature is not finished before that. Use `frappe-load-test` as well when many people will use the feature at once. Say plainly which of these you ran and which you did not.
