---
name: frappe-backup
description: Back up Frappe / ERPNext sites with their files into a safe dated folder, check that every backup can really be read, and restore one into a test site or the real site. Use when the user says "backup", "backup my site", "backup all sites", "restore", "is my backup good", "schedule backups", or before any update, migration, app install or risky change. v15 and v16.
license: MIT
---

# Back up and restore Frappe sites

## What to know first

`bench backup`, and the backup job bench puts in crontab, are not enough by themselves:

- They **delete files in `sites/<site>/private/backups` older than 23 hours** (setting: `keep_backups_for_hours`). Usually only one day is left.
- Without `--with-files`, uploaded files and attachments are missing.
- They sit on the same disk as the site.

So this skill writes to its own folder, `~/frappe-backups/<bench>/<site>/<date>`, which Frappe never cleans.

## 1. Choose

Ask which sites, unless the user said so: one, several, or all. If there are several benches, show them with their sites first. Making a backup does not change the site's data. One side effect: Frappe itself then removes its own files older than 23 hours from `private/backups`. If the user wants to keep one of those, copy it out first.

## 2. Back up

    <this skill>/scripts/backup.sh BENCH [--to FOLDER] [SITE ...]

No site name means every site of that bench. No password is needed. Large sites take minutes: run it in the background.

It backs up database, files and config, then checks that the database file is complete, the archives open and the config can be read. It also saves the exact version of every app. Report each line as printed. **`FAIL` means there is no good backup**: show the reason from `backup.log`, fix it and run again. Never call a backup good without `OK`.

The script checks that the files are readable. Only a test restore (step 4) proves that the site works again; offer one for important sites.

## 3. Keep it safe

Tell the user, briefly:

- The folder holds client data and database passwords. Never put it in Git or a public place, and never print the `site_config_backup.json`.
- A copy on this computer does not help if the disk breaks. Suggest a USB disk or cloud folder. Do not upload it yourself unless asked, and to the exact place the user names.
- If the output says `encrypted`, the `backup_encryption_key` from the site's `site_config.json` must be kept somewhere else, by the user. Do not print it.

Never delete old backups without asking. Show the list with sizes and let the user choose; always keep the newest `OK` one.

**Daily backup**, only if asked: show the line first, then add it without touching other lines.

    (crontab -l 2>/dev/null; echo "30 20 * * * <this skill>/scripts/backup.sh BENCH >> $HOME/frappe-backups/backup.log 2>&1") | crontab -

Nothing is deleted automatically, so mention how much space one run takes.

## 4. Test a restore (safe)

Restore into a **new** site, never into a site in use. The bench needs the same apps as the backup, at the same or a newer version: compare with `apps.txt` in the backup folder. The user types the passwords in their own terminal:

    cd BENCH && bench new-site restore-test.localhost

Then, **before** restoring, so that the copy cannot send mail to real customers:

    python3 <this skill>/scripts/prepare_restore.py BENCH restore-test.localhost BACKUP_FOLDER

Then the user runs (it asks for the MariaDB root password):

    bench --site restore-test.localhost restore BACKUP_FOLDER/<...>-database.sql.gz \
      --with-public-files BACKUP_FOLDER/<...>-files.tar --with-private-files BACKUP_FOLDER/<...>-private-files.tar

If the bench has newer apps than the backup, run `bench --site restore-test.localhost migrate` (Redis must be running, so the user starts the bench).

Check: `list-apps` matches, and record counts of a few DocTypes the user cares about match the original. The restored site has the **original** Administrator password. When finished, ask before removing it with `bench drop-site restore-test.localhost`, which the user runs.

## 5. Restore the real site

This replaces everything entered since the backup. Do it only when the user clearly asks for that site by name.

1. Say the site, the date of the backup, and that newer data is lost.
2. Back up the current state first (step 2), even if the site is broken. If that fails, stop and tell the user.
3. Ask for a clear yes.
4. The user runs the `restore` command on the real site. Do not use `prepare_restore.py` here. If the site was recreated, its `encryption_key` must be put back from the backup's config, or saved passwords stop working.
5. Migrate if the apps are newer, then check as in step 4.

Never add `--force` to skip a warning; explain the warning instead. Never put a password in a command or in chat.
