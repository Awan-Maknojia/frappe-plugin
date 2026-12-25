---
name: frappe-update
description: Update a Frappe / ERPNext bench safely within its version (v15 stays v15, v16 stays v16) - check for blockers, back up every site, show what will change, update, verify, and roll back if it fails. Use when the user says "update bench", "bench update", "update erpnext", "get the latest version", "update failed", or when sites are stuck in maintenance mode after an update. Not for moving from v15 to v16.
license: MIT
---

# Update a bench safely

## What to know first

- One update migrates **every site** of the bench, also when only one app is updated.
- `bench update` turns maintenance mode on **before** it checks for unsaved changes. If it stops at any point, all sites stay down until somebody turns it off.
- Code can go back by itself; a migrated database cannot. Going back needs the backup.

Never use `--reset` (throws away local work), `--force`, or `--no-backup` without an `OK` backup from step 3.

## 1. Check

Ask which bench if there are several. Then, read-only:

    <this skill>/scripts/check_update.sh BENCH

- `BLOCK ... unsaved-changes`: show `git status` and `git diff --stat` of that app. The user chooses: commit it, keep the app out of this update, or stash it. Never stash, discard or commit by yourself.
- `BLOCK ... cannot reach` or `branch does not exist`: leave the app out, or the user fixes the login or branch.
- `BLOCK ... not a git repository`: `bench update` stops halfway on such an app. With the user's agreement run `git init` and make a first commit in it; a remote is not needed.
- `BLOCK Redis`: the user runs `bench start` in their own terminal. Never start it yourself.
- `WARN maintenance mode`: an earlier update failed. Find out why before starting a new one (step 6).
- `develop-branch`: say that it can break at any time.
- Update `frappe`, `erpnext` and `hrms` **together**: a new ERPNext often needs the newest Frappe. If one of them is blocked, solve that first; do not update the others alone.

## 2. Show what will change

For each app to update, fetch (this changes no code) and summarise in plain words:

    git -C apps/APP fetch REMOTE BRANCH && git -C apps/APP log --oneline HEAD..FETCH_HEAD | grep -iE 'feat|fix|!:' | head -30

Point out what touches the user: breaking changes, and anything the custom apps override. Compare `override_doctype_class`, `extend_doctype_class`, `override_whitelisted_methods` and `doc_events` in the custom apps' `hooks.py` with the changed files.

## 3. Back up

Use the `frappe-backup` skill for **all sites** of the bench. Every line must say `OK`; with one `FAIL`, stop. Keep the folder names: `apps.txt` inside them holds the exact versions to go back to.

For a site with real customers, offer a rehearsal first: a second bench, the backup restored there, the update tried there.

## 4. Ask, then update

Tell the user: the apps and versions, the sites that will be down, where the backups are. Wait for a clear yes. Then, with Node 18 for v15 or 24 for v16, in the background:

```bash
export NVM_DIR="$HOME/.nvm"; . "$NVM_DIR/nvm.sh" --no-use; export PATH="$HOME/.local/bin:$PATH"
nvm use $NODE && cd BENCH && bench update --apps frappe,erpnext,hrms --no-backup
```

Always name the apps in `--apps`, only the ones that are ready. `--no-backup` is right here only because step 3 made and checked a better one.

## 5. Verify

- The command ended with exit code 0. The last lines alone are not proof.
- `check_update.sh` shows `latest` for the updated apps and no maintenance warning.
- `bench --site SITE list-apps` works for every site.
- The user restarts the bench (Ctrl+C, `bench start`), or `sudo supervisorctl restart all` on a live server. Then every site answers: `curl -s -o /dev/null -w '%{http_code}' -H "Host: SITE" http://127.0.0.1:PORT/login` gives 200.
- The user opens one or two everyday screens in the custom apps.

Report old and new version of each app, the sites, and the backup folder.

## 6. If it fails

Read the first real error, not the last line. The sites are down now, so first tell the user that, and the two ways out:

**Go forward** (usual): fix the cause, then run the rest again. It is safe to repeat.

    bench update --patch --build --requirements --no-backup

**Go back**: needs a clear yes, because entries made after the backup are lost.

1. For each updated app, take the version from `apps.txt` in the backup folder: `git -C apps/APP reset --keep OLD_VERSION`. `--keep` refuses if there is unsaved work.
2. `bench setup requirements`
3. If any site was already migrated, the user restores the database of **every** migrated site from the backup, in their own terminal (`frappe-backup`, step 5). Old code on a migrated database is not safe.
4. `bench build`

**Then turn maintenance off**, in both cases, and only when the sites are healthy:

    bench config set-common-config -c maintenance_mode 0 -c pause_scheduler 0

If the update stopped before it pulled anything (typically "You have local changes"), nothing was changed: check that the versions equal `apps.txt`, then only turn maintenance off.
