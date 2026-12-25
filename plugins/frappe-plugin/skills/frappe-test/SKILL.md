---
name: frappe-test
description: Test a Frappe / ERPNext feature the way the person who will use it does - unit and permission tests per role, then a real browser that logs in, types, saves, submits and takes screenshots on desktop and phone. Use after writing or changing Frappe code, when asked to test, verify or make a screen look right, or before calling a feature finished. v15 and v16.
license: MIT
---

# Testing Frappe like the person who will use it

## 0. Safe site first

Tests write data. Never use a site that holds real data, even a local copy of a client's site, without the user's clear yes: saving there can also send emails and call other systems.

Make a throwaway site (ask first: it needs the MariaDB admin password, which the user types):

    bench new-site <name>.test --install-app erpnext --install-app <app>
    bench --site <name>.test set-config allow_tests true
    bench --site <name>.test set-config mute_emails 1

Finish the setup wizard once, or the desk answers 403 to normal users.

## 1. Who uses it?

Write down, before testing: each role, what that person wants to do, and what they must **not** be able to do. If the request does not say, take it from the DocType permissions and ask about what is unclear. Test as those users, never only as Administrator, who passes every permission check.

## 2. Server tests

In `test_<doctype>.py`; see `../frappe-code/examples/lab_desk/lab_desk/lab_desk/doctype/lab_request/test_lab_request.py`. Cover:

- The normal path, with the values worked out by hand
- Wrong input: empty, zero, negative, too long, missing rows
- Wrong totals or status sent by the browser are ignored
- Every role: allowed actions work; forbidden ones raise `frappe.PermissionError`; other people's records are hidden in the list **and** by name
- Save, submit, cancel, amend; the action done twice; an old copy saved over a newer one

Run:

    bench --site <name>.test run-tests --module <app>.<module>.doctype.<x>.test_<x>

Rules: call `super().setUpClass()`; go back to Administrator with `self.addCleanup(frappe.set_user, "Administrator")`; no `frappe.db.commit()`; do not depend on data that happens to be on the site. For a bug fix, first see the new test fail without the fix.

`Throttled` means more than 60 users were created within the hour: `bench --site <name>.test set-config -p throttle_user_limit 100000` (`-p` keeps it a number).

## 3. Browser test

`scripts/ui_check.mjs` drives Chrome. Copy `examples/lab_request_ui.json` and describe the person's task. Steps: `fill`, `row`, `save`, `submit`, `click` (a visible page button, or `"Create > Sales Invoice"` for a menu), `absent` (a button this person must not have), `open` (an existing document), `plus` (the "+" under Connections), `cell` (change an existing row), `expect` (values on the form, `items.0.qty` for a row), `shot`; leave out `form` to start with `open`. `examples/lab_sample_collection_ui.json` follows one document into the next, as a second person; add `expect_error` when the step must be refused.

    nvm use 24                     # needs Node 20 or newer, also on a v15 bench
    npm i playwright-core          # in a scratch folder, never in the bench
    FRAPPE_PASSWORD=... node <this skill>/scripts/ui_check.mjs --modules <scratch>/node_modules \
      --url http://127.0.0.1:<port> --site <name>.test --user <person> --scenario ui.json --out <scratch>/shots

It fails on script errors, failed requests, unexpected error dialogs, wrong values and pages wider than the screen. A 403 may be your scenario opening something the role should not see.

Changed JS or CSS bundles need `bench build --app <app>` first.

## 4. Look at every screenshot

The script cannot judge looks. Open each image, desktop and phone, and check: heading shown twice, badge different from the status field, cut-off text, empty columns, numbers not aligned, wrong field order, a button that should not be there. Fix, run again, look again.

## 5. Report

Say which roles, versions and screens were tested, what failed and was fixed, and what was not tested. Never write "no issues": write what was checked.
