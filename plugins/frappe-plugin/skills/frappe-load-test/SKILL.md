---
name: frappe-load-test
description: Simulate up to 1000 or more real Frappe users creating, opening, updating, listing and submitting documents at the same time, and prove that nothing is lost, duplicated, overwritten or visible to the wrong person. Use when asked for load, stress, concurrency, race condition or "1000 users" testing of a Frappe / ERPNext app. v15 and v16.
license: MIT
---

# 1000 users on a Frappe app

Speed is the smaller half. The test mainly proves that the data stays right when people work at the same moment.

## Safety

Only a throwaway site on this machine. The script refuses any site whose own `site_config.json` lacks `load_test_site` and `mute_emails`, and any server that is not local. **Never add those keys to a site with real data to get past the refusal**; create a new site (see the `frappe-test` skill). It leaves its users and documents behind: drop the throwaway site when finished, after asking.

    bench --site <name>.test set-config load_test_site 1
    bench --site <name>.test set-config mute_emails 1

## Run

1. Copy `examples/lab_request.json` and describe the DocType:

   | key | meaning |
   | --- | --- |
   | `roles` | roles of the test users |
   | `create`, `update` | field values; `{run}` and `{n}` are filled in |
   | `text_field` | an editable Data field that starts with `{run}` in both `create` and `update` |
   | `expect` | values the server must have calculated after create |
   | `private` | `true` if users may see only their own documents |
   | `submit`, `once_method` | optional: a controller method that may succeed only once |

   Link fields need records that exist on the site.

2. Start a real server. `bench start` uses a development server, so its speed says nothing. From `sites/`:

       ../env/bin/gunicorn -b 127.0.0.1:8100 -w 6 --threads 4 --worker-class gthread --preload -t 120 frappe.app:application

   Also run Redis and a worker (`bench worker`).

3. From `sites/`, with one private state file (it holds API keys) outside the project:

       ../env/bin/python <this skill>/scripts/load_test.py setup  --scenario s.json --state <scratch>/state.json --site <name>.test --users 1000
       python3 <this skill>/scripts/load_test.py run    --scenario s.json --state <scratch>/state.json --url http://127.0.0.1:8100 --users 20 --concurrency 10
       python3 <this skill>/scripts/load_test.py run    --scenario s.json --state <scratch>/state.json --url http://127.0.0.1:8100 --users 1000 --concurrency 100
       ../env/bin/python <this skill>/scripts/load_test.py verify --scenario s.json --state <scratch>/state.json

   Start with 20 users to find mistakes in the scenario. `--concurrency` is how many work in the same instant; 1000 people at their desks are rarely more than 100. Run one test at a time and wait until the queue is empty, or the times are wrong. Run `verify` after each `run`: it checks the last one.

## What it checks

Every answer and calculated value; no name given twice; an old copy cannot overwrite a newer one; 20 tabs editing one document lose no saved edit; 20 simultaneous clicks run `once_method` exactly once; with `private`, no one lists, opens or edits another person's document; afterwards the database holds exactly what users were told was saved, and the Error Log has nothing new apart from the refusals the test provokes itself.

It does not cover reports, printing, file uploads, desk page loading or other DocTypes.

## Reading a failure

- **`double click ... worked N times`**: read the status with `for_update=True` before changing it.
- **`foreign open` / `list`**: `has_permission` or `permission_query_conditions` is missing or wrong.
- **`lost update` / `stale save`**: something writes with `db_set` or SQL without locking.
- **`busy`, `QueryDeadlockError`, error 1020 "Record has changed since last read"**: MariaDB 11.6.2 and later turn `innodb_snapshot_isolation` ON. No data is damaged, but people get errors. Measured on MariaDB 11.8 with `naming_series` and 20 people at once: 55-67% of saves refused with ON, 0 of 2003 with OFF, on v15 and v16. Check with `SHOW VARIABLES LIKE 'innodb_snapshot_isolation'`. Turning it off (`innodb_snapshot_isolation=OFF` under `[mysqld]`) affects every database on that server and is the user's decision.
- **Slow `create`**: `naming_series` makes creators wait in line; shorten `validate` and `on_submit`, or use random names.

To trust a PASS on new code, once remove a lock or permission check in a scratch copy and see the test fail.

Report the numbers with the machine, worker count and concurrency. The server and the 1000 users share one computer here, so production times will differ.
