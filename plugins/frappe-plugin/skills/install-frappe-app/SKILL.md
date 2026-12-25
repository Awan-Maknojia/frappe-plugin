---
name: install-frappe-app
description: Add Frappe apps such as ERPNext, HRMS, CRM, Helpdesk, LMS, Payments or a custom Git app to an existing bench, then install them on the site the user picks. Asks which app first, downloads it on the branch that matches V15 or V16, then asks which site. Use when the user says "install app", "install erpnext", "install hrms", "add an app to my site", "get-app", or wants more apps after installing Frappe.
license: MIT
---

# Install Frappe apps

Order: ask the app, choose the bench, download the app, ask the site, back up, install, verify. This skill needs an existing bench; if there is none, use the `install-frappe` skill first.

Never run `bench start`, and never stop, restart or update an existing bench.

## 1. Ask which app

Use AskUserQuestion with multiSelect: **"Which apps do you want to install?"** with ERPNext, HRMS, CRM and Helpdesk as options. "Other" takes any other name or a Git URL. Skip it if the user already named the apps.

| App | Repository | Needs first |
|---|---|---|
| erpnext | `frappe/erpnext` | - |
| hrms | `frappe/hrms` | erpnext |
| payments | `frappe/payments` | - |
| crm | `frappe/crm` | - |
| helpdesk | `frappe/helpdesk` | telephony |
| telephony | `frappe/telephony` | - |
| lms | `frappe/lms` | payments |
| webshop | `frappe/webshop` | payments, erpnext |
| insights | `frappe/insights` | - |
| builder | `frappe/builder` | - |
| wiki | `frappe/wiki` | - |
| drive | `frappe/drive` | - |
| print_designer | `frappe/print_designer` | - |
| india_compliance | `resilient-tech/india-compliance` | erpnext |

An app from any other source runs its own code on this computer. Name the repository and get the user's confirmation before downloading it, unless they gave the URL themselves.

## 2. Find the benches and choose one

```bash
for d in ~/*/ ~/*/*/; do
  [ -f "$d/sites/apps.txt" ] && [ -d "$d/apps/frappe" ] || continue
  echo "BENCH ${d%/} frappe $(grep -oP '__version__ = "\K[^"]+' "$d/apps/frappe/frappe/__init__.py")"
  echo "  apps: $(ls "$d/apps" | tr '\n' ' ')"
  for s in "$d"/sites/*/site_config.json; do [ -f "$s" ] && echo "  site: $(basename "$(dirname "$s")")"; done
done
```

If there is more than one bench, ask which one, showing its Frappe version. The major version decides the branch: 15 or 16. Never print `site_config.json`; it holds the database password.

## 3. Choose the branch

Set `REPOS` to the repositories needed, including those under "Needs first". Leave out apps already in the bench's `apps` folder.

```bash
V=16; REPOS="frappe/erpnext frappe/hrms"
for r in $REPOS; do (
  b=$(timeout 30 git ls-remote --heads "https://github.com/$r" "version-$V" main master | sed 's#.*refs/heads/##')
  for c in version-$V main master; do grep -qx "$c" <<<"$b" && { echo "$r $c"; exit; }; done
  echo "$r NO_STABLE_BRANCH"
) & done; wait
```

- Always use `version-15` or `version-16` when it exists.
- For `main` or `master`, read the app's `pyproject.toml` on that branch and check that `[tool.bench.frappe-dependencies]` allows this bench's exact Frappe version. If it does not, tell the user and stop for that app.
- `NO_STABLE_BRANCH`: only a development branch exists (`telephony` is one). Tell the user and get their agreement before using `develop`.
- If the app needs a newer Frappe than the bench has, say so. Do not run `bench update` yourself; it changes every site on the bench.

## 4. Download the app

Set `NODE` to 18 for V15 or 24 for V16. Download required apps first, one at a time, because parallel downloads into one bench conflict. Run it in the background; it can take several minutes.

```bash
export NVM_DIR="$HOME/.nvm"; . "$NVM_DIR/nvm.sh" --no-use
export PATH="$HOME/.local/bin:$PATH"
nvm use $NODE && cd "$BENCH_DIR" && bench get-app --branch "$BRANCH" "https://github.com/$REPO"
```

- App already in the bench: skip the download and keep its current branch. Never use `--overwrite`; it deletes the folder, including uncommitted work.
- If it fails, show the real error and stop. Do not continue to the site.

## 5. Ask which site

Only after the download worked, list the bench's sites with the apps each already has:

```bash
cd "$BENCH_DIR"
for s in sites/*/site_config.json; do n=$(basename "$(dirname "$s")"); (
  o=$(timeout 60 bench --site "$n" list-apps 2>&1) && echo "$n: $(awk 'NF{print $1}' <<<"$o" | tr '\n' ' ')" || echo "$n: could not read: $(tail -1 <<<"$o")"
) & done; wait
```

Use AskUserQuestion: **"Which site should I install <apps> on?"** Allow several. With more than four sites, print the list and ask the user to type the names. Always ask, even if there is only one site, and never choose for them. Leave out sites that already have the app.

## 6. Back up, then install

`install-app` changes the site's database and cannot simply be undone, so back up first. No password is needed. Prefer the `frappe-backup` skill if it is installed: it includes the files, checks the backup, and keeps it longer than the 23 hours of `bench backup`.

```bash
cd "$BENCH_DIR" && bench --site "$SITE" backup && bench --site "$SITE" install-app $APPS
```

Put required apps first in `APPS`, for example `erpnext hrms`. Do one site at a time. If the backup fails, do not install.

If the install fails:

- Redis connection error: ask the user to run `bench start` in their own terminal, then try again.
- Any other error: show it and stop. Do not use `--force`, and do not uninstall the app or restore the backup without asking.

## 7. Verify and report

```bash
cd "$BENCH_DIR" && bench --site "$SITE" list-apps
```

Say it is installed only if the app is in that list. Report the app, version, branch, site and backup location. Then tell the user to restart their bench if it is running (Ctrl+C, then `bench start`) and reload the browser. ERPNext shows a setup wizard at the first login on a new site.
