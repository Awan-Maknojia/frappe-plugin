---
name: frappe-speed
description: Find out why a Frappe / ERPNext page, list, report, form, save or background job is slow, fix the real cause, and prove it with times before and after. Use when the user says "slow", "takes too long", "speed up", "optimise", "timeout", "report is loading forever", "server is hanging". v15 and v16.
license: MIT
---

# Make Frappe faster

**Measure, change one thing, measure again.** Without a time before and after, nothing was improved.

## 1. What exactly is slow?

Ask: which screen, for which user, with which filters, how long, since when, always or only at certain hours? Then see which kind it is:

| Slow | Look at |
| --- | --- |
| One report, list or button | Step 2 |
| Everything, always | Step 4, the server |
| Everything, at certain hours | Scheduled jobs, backups, a big report by one person |
| Only the first time | Cache is filled then; usually fine |
| Page shows late, but the server answered fast | Browser: too many calls or rows in the client script |

## 2. Measure

    python3 <this skill>/scripts/measure.py BENCH SITE --user PERSON --explain --report "Name" --filters '{...}'

Instead of `--report`: `--list "DocType"`, `--doc "DocType" NAME`, or `--call app.module.function --kwargs '{...}'`. The database is opened read-only, so it is safe for data, but a heavy report also slows a live site: use a copy, or a quiet hour. `--allow-writes` only on a test site.

Measure as the real user: permission rules can be the slow part. A test site with 50 records shows nothing; use a restored copy (`frappe-backup` skill) or enough invented records.

For saving or a whole page: the **Recorder** in the desk (search "Recorder"), or `bench --site SITE mariadb` with `SHOW FULL PROCESSLIST` while it is slow.

## 3. Read the result, fix the cause

| You see | Cause | Fix |
| --- | --- | --- |
| Same query 50 times | Query in a loop | Fetch all at once before the loop: `get_all(..., {"name": ["in", names]})` into a dict |
| `key NONE`, many rows | No index for the filter | `search_index` on the field, or `frappe.db.add_index` in a patch for several fields together |
| Index exists, not used | `like '%x'`, a function around the column, wrong type | Filter without them |
| Few queries, long time in Python | Heavy loop, `get_doc` for one value | `get_value` or `get_all` with only the needed fields; let the database add up |
| Many rows sent | No limit or filter | Required date range, limit |
| Slow save | Work in `validate` or `on_update` that nobody waits for | `frappe.enqueue(..., enqueue_after_commit=True)` |
| Same settings read each time | | `get_cached_value`, `get_cached_doc` |
| Same result for all, rarely changes | | `redis_cache` with a time limit, and clear it when the data changes |

- Every index makes writing a little slower: add only one that a measured query uses, and check with `--explain` that it is used.
- Never cache something that depends on the user's permissions without the user in the key.
- Do not remove a permission check to win time.
- Very long reports: Prepared Report.
- Slow code in ERPNext itself: first look whether a newer version fixes it. Never edit it.

## 4. The server

- `free -h`, `df -h`, `uptime`: memory full and swapping makes everything slow.
- MariaDB `innodb_buffer_pool_size`: up to half of the memory on a server that also runs Frappe.
- Workers: `gunicorn_workers` about 2 x CPU + 1; jobs waiting: `bench --site SITE doctor`.
- Large tables: Version, Error Log, Email Queue, Access Log. Set days in **Log Settings**; do not delete by SQL.
- `developer_mode` off on a live site.

Changing server settings needs the user's yes, one at a time, with the old value written down.

## 5. Prove it

Same command, same data, same user, at least 5 runs: time and number of queries before and after. **And the result must be the same**: compare the rows or totals of old and new, for a normal user too. Run the app's tests.

Report in a small table: what, before, after, what was changed. If the gain is within the normal spread of the runs, say that it did not help and take the change out again.
