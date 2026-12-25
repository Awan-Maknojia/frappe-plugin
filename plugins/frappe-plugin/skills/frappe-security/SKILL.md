---
name: frappe-security
description: Security check of a Frappe / ERPNext custom app or site - who can see or change what, functions open to guests, missing permission checks, SQL injection, passwords in code, unsafe HTML, risky site settings - with the worst problems first, proof and a fix. Use when the user says "security check", "is my app safe", "audit", "check permissions", "can customers see this", or before giving an app to a client or putting it live. v15 and v16. Only for apps and sites the user owns or may test.
license: MIT
---

# Security check of a Frappe app

The question behind everything: **what can a person do that they should not?** Think as four people: a stranger without login, a customer on the portal, an employee with a small role, an employee who left.

## 1. Agree on what

Which app or site, and who uses it with which roles. Check only the user's own app unless asked; upstream apps have their own security team. Reading code needs no permission. Trying an attack needs a test site, never a live or client site.

## 2. Scan

    python3 <this skill>/scripts/scan.py apps/APP [--all]

It finds suspicions, not verdicts. Many MEDIUM lines are harmless, and it cannot see wrong logic.

## 3. Read the code behind it

For **every HIGH and MEDIUM** line, open the code and decide: real, or safe because of what? Drop the safe ones. Then look for what no scanner sees:

- Every `@frappe.whitelist` function: take the name of a record of another customer or company. Does it still answer? A logged-in portal customer can call all of them.
- `ignore_permissions`: is the check done before it, with the right document?
- Lists and documents: `permission_query_conditions` and `has_permission` agree; reports filter by the same rule; attachments of private documents are private files.
- Amounts, prices, discounts, status and owner: recalculated on the server or trusted from the browser?
- `allow_guest`: what does it reveal, can it be used to guess emails or numbers, is it rate limited? Webhooks: is the signature checked, with `hmac.compare_digest`?
- Roles in the DocTypes: does each role need every right it has? Who has export, and who can delete?
- Fields only some people may see (salary, cost): `permlevel`, and not sent by an own function anyway.

## 4. Site settings

Look at the names and values of these keys only; never print `db_password`, `encryption_key` or other secrets.

| Setting on a live site | Should be |
| --- | --- |
| `developer_mode`, `allow_tests` | off |
| `ignore_csrf` | not set |
| `allow_cors` | not `*` |
| `server_script_enabled` | off unless used; who may write scripts? |
| Administrator | strong password, not used for daily work |
| Users | leavers disabled; few System Managers; two-factor for them |
| Frappe, ERPNext | recent version (`frappe-update` skill) |
| Address | HTTPS; MariaDB and Redis not reachable from outside |

## 5. Prove it

On a test site, for each important finding, write a test that logs in as the wrong person (`frappe.set_user`) and shows the problem. It becomes the proof that the fix works. If something could not be tried, say "not proven".

## 6. Report

Worst first. For each: **what a person could do** in one plain sentence, where (`file:line`), proof, and the fix. Levels: *Critical* (stranger or customer gets or changes data), *High* (employee without the right), *Medium* (needs special conditions), *Low* (good practice).

Then say what was checked and what was not. Never say "the app is secure": say what was found. A key found in code or in Git must be **replaced** at the provider; deleting the line does not help. Do not print the key in the report, and do not put the report in a public repository.

Fix only when asked: use the `frappe-code` skill, one problem at a time, test first, and check as the right person too, so that nobody is locked out.
