#!/usr/bin/env python3
"""Make a throwaway site safe before a backup is restored into it.

usage: prepare_restore.py BENCH TEST_SITE BACKUP_FOLDER

Stops outgoing mail and scheduled jobs, and copies the encryption key from the backup, without which saved
passwords (email accounts, API secrets) cannot be read. Prints no secrets.
"""

import json
import os
import sys
from pathlib import Path

if len(sys.argv) != 4:
	sys.exit(__doc__)
target = Path(sys.argv[1]).expanduser() / "sites" / sys.argv[2] / "site_config.json"
backups = [p for p in Path(sys.argv[3]).expanduser().glob("*-site_config_backup*.json") if "-enc" not in p.name]
if not target.is_file():
	sys.exit(f"ERROR no such site: {sys.argv[2]}")
if len(backups) != 1:
	sys.exit("ERROR need exactly one unencrypted *-site_config_backup.json in the backup folder")

config, saved = json.loads(target.read_text()), json.loads(backups[0].read_text())
if config["db_name"] == saved["db_name"]:
	sys.exit("ERROR this is the site the backup came from, not a test site. Nothing was changed.")
config.update(mute_emails=1, pause_scheduler=1)
if key := saved.get("encryption_key"):
	config["encryption_key"] = key
temporary = target.with_suffix(".tmp")
temporary.write_text(json.dumps(config, indent=1, sort_keys=True))
os.replace(temporary, target)
print(f"OK {sys.argv[2]}: mail off, scheduler off, encryption key {'copied' if key else 'not in the backup'}")
