---
name: frappe-fix
description: Find and fix what is wrong with a Frappe / ERPNext bench, site or custom app - error messages and tracebacks, site not opening, blank page, 404/500/502/503, bench start failing, login problems, migrate failing, jobs or emails not running, button or script not working. Use when the user pastes a Frappe error, or says "site not opening", "not working", "error", "fix this", "bench problem". v15 and v16.
license: MIT
---

# Fix a Frappe problem

Find the cause first, then change one thing. Do not try fixes at random: `bench migrate`, `bench update`, `--force` and reinstalling hide the cause and can make it worse.

## 1. Understand

From the message, or ask in one go: which site, what the person did, what they saw, since when, and what changed just before (update, new code, new app). If they pasted a traceback, start with that.

## 2. Look (read-only)

    python3 <this skill>/scripts/diagnose.py BENCH [--days 7]

It shows services, each site's answer, maintenance mode, the most frequent recent errors, and uncommitted code. Then look closer:

- **Traceback**: read from the bottom. The last line says what; the lowest line inside `apps/<custom app>` usually says where. Open that code.
- `logs/web.error.log`, `logs/worker.error.log`, `logs/schedule.log`, `sites/SITE/logs/frappe.log`
- Errors shown to users are in the **Error Log** DocType. Read the newest ones:
  `bench --site SITE execute frappe.get_all --kwargs "{'doctype':'Error Log','fields':['creation','method','error'],'order_by':'creation desc','limit':5}"`
- Browser problem: the first red line in the console, and the failed request.
- Jobs: `bench --site SITE doctor`

Logs can hold client data and secrets: quote only the lines that matter.

## 3. Usual causes

| Sign | Usual cause | Fix |
| --- | --- | --- |
| Connection refused, port 11000 or 13000 range | Redis is not running | The user runs `bench start` |
| "Address already in use" | Another bench has the port | Stop that one, or give this bench its own ports. Ask; do not kill it |
| 503, "updating" page | Maintenance mode left on by a failed update | `frappe-update` skill, step 6 |
| 404 "site does not exist" | Host name is not the folder name in `sites/`, or missing in `/etc/hosts` | Correct name, or `bench use SITE` |
| `ModuleNotFoundError: <app>` | App in `apps.txt` or installed on the site, but its folder or Python install is missing | `bench get-app` or `bench setup requirements` |
| `ModuleNotFoundError: <library>` | Missing in the app's `pyproject.toml` | Add it there, then `bench setup requirements` |
| `ImportError: cannot import name` | Custom code uses something that moved, often after an update | Find the new place in this bench's source |
| Unknown column, table does not exist | Code is newer than the database | `backup`, then `bench --site SITE migrate` |
| Access denied for user `_xxxx` | Database password in `site_config.json` does not match MariaDB | Have the user reset it for that database user; common after a copy or restore |
| `Encryption key is invalid` | Site restored without its `encryption_key` | Put the key back from the backup's config |
| No permission, 403 | Role or User Permission | Check as that user; do not add `ignore_permissions` |
| Button or change does nothing | Old JavaScript | `bench build --app APP`, `clear-cache`, reload with Ctrl+Shift+R |
| `OutgoingEmailError` | No default outgoing Email Account | The user sets it up; on a test site set `mute_emails` |
| Jobs do not run | Scheduler off or paused, or no worker | `bench --site SITE scheduler status`; turn it on only after asking, since waiting emails may go out |
| `TimestampMismatchError` | Two people, or code that saves the same document twice | Reload, or fix the double save |
| `QueryDeadlockError` | Two people changed the same record at once | Trying again works; if frequent, shorten the transaction |

The table gives a suspicion, not the answer: confirm it with a log line or by reproducing it before changing anything.

## 4. Fix

Say in two or three plain sentences: what is wrong, the proof, and the fix. Then:

- Free to do: reading, `clear-cache`, `bench build`, and code changes in the user's own custom app when they asked for the fix.
- **Ask first**: `migrate`, `setup requirements`, config changes, turning the scheduler on, anything on a live server. Back up with `frappe-backup` before anything that changes the database.
- Never: edit `frappe`, `erpnext` or `hrms` (use the `frappe-code` skill to extend them), change data with SQL to make an error go away, delete logs, reset passwords, run `bench start`, or stop another bench.
- For code, write a test that fails because of the bug first, on a test site, then fix it.

## 5. Prove it

Do the thing that failed, again, and see it work; run `diagnose.py` again. A missing error message alone is not proof. If you cannot reproduce or check it, say so.

Tell the user what was wrong, what was changed, and how to avoid it. If the cause was not found, say what was ruled out and what is needed next.
