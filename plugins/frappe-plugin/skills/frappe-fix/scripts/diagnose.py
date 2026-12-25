#!/usr/bin/env python3
"""Show the health of a Frappe bench and its recent errors. Reads only; changes nothing, prints no passwords.

usage: diagnose.py BENCH [--days 2]
"""

import argparse
import collections
import json
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

parser = argparse.ArgumentParser(usage=__doc__)
parser.add_argument("bench")
parser.add_argument("--days", type=float, default=2)
args = parser.parse_args()
bench = Path(args.bench).expanduser().resolve()
if not (bench / "sites/apps.txt").is_file():
	raise SystemExit(f"ERROR {bench} is not a bench")
common = json.loads((bench / "sites/common_site_config.json").read_text())


def say(ok, text):
	print(f"{'OK  ' if ok else 'BAD '} {text}")


def listening(port):
	with socket.socket() as s:
		s.settimeout(2)
		return s.connect_ex(("127.0.0.1", port)) == 0


version = re.search(r'__version__ = "([^"]+)', (bench / "apps/frappe/frappe/__init__.py").read_text())
print(f"Bench {bench}, frappe {version[1] if version else 'unknown'}")
for name in ("redis_cache", "redis_queue"):
	if match := re.search(r":(\d+)", str(common.get(name, "")).split("//")[-1]):
		say(listening(int(match[1])), f"{name} on port {match[1]}")
web = int(common.get("webserver_port", 8000))
web_up = listening(web)
say(web_up, f"web server on port {web}" + ("" if web_up else " (bench is not started)"))
socket_file = common.get("db_socket")
if common.get("db_host") in (None, "localhost", "127.0.0.1"):
	up = Path(socket_file).exists() if socket_file else listening(int(common.get("db_port") or 3306))
	say(up or Path("/run/mysqld/mysqld.sock").exists(), "MariaDB")
free = shutil.disk_usage(bench).free / 2**30
say(free > 2, f"{free:.0f} GB disk space free")

for config in sorted((bench / "sites").glob("*/site_config.json")):
	site = config.parent.name
	try:
		own = json.loads(config.read_text())
	except ValueError as e:
		say(False, f"{site}: site_config.json is broken ({e})")
		continue
	merged = {**common, **own}
	notes = [flag for flag in ("maintenance_mode", "pause_scheduler") if merged.get(flag)]
	ok = "maintenance_mode" not in notes
	if web_up:
		request = urllib.request.Request(f"http://127.0.0.1:{web}/login", headers={"Host": site})
		try:
			status = urllib.request.urlopen(request, timeout=20).status
		except urllib.error.HTTPError as e:
			status = e.code
		except OSError as e:
			status = type(e).__name__
		ok = ok and status == 200
		notes.append(f"login page {status}")
	else:
		notes.append("not opened, the web server is off")
	say(ok, f"site {site}" + (f": {', '.join(notes)}" if notes else ""))

print(f"\nErrors in logs changed in the last {args.days:g} days (count, last file, error):")
errors, where = collections.Counter(), {}
last_line = re.compile(r"^((?:[A-Za-z_]\w*\.)*[A-Z]\w*(?:Error|Exception|NotFound|Exist|Timeout|Throttled|Mismatch)\w*)(?:: ?(.*))?$")
logs = [*(bench / "logs").glob("*.log"), *(bench / "sites").glob("*/logs/*.log")]
for log in sorted(logs, key=lambda p: p.stat().st_mtime):
	if time.time() - log.stat().st_mtime > args.days * 86400:
		continue
	with log.open("rb") as f:
		f.seek(max(0, log.stat().st_size - 2_000_000))
		for line in f.read().decode(errors="replace").splitlines():
			if match := last_line.match(line.strip()):
				key = f"{match[1]}: {re.sub(r'[0-9a-f]{8,}|[0-9]+', '#', match[2] or '')[:150]}"
				errors[key] += 1
				where[key] = log.relative_to(bench)
for key, count in errors.most_common(12):
	print(f"{count:>6}  {where[key]}  {key}")
if not errors:
	print("  none")

print("\nUncommitted code (a likely cause when something just stopped working):")
dirty = False
for app in sorted((bench / "apps").iterdir()):
	if (app / ".git").exists():
		out = subprocess.run(["git", "-C", app, "status", "--porcelain"], capture_output=True, text=True).stdout
		last = subprocess.run(["git", "-C", app, "log", "-1", "--format=%cs %s"], capture_output=True, text=True).stdout
		if out:
			dirty = True
			print(f"  {app.name}: {len(out.splitlines())} files, last commit {last.strip()[:80]}")
if not dirty:
	print("  none")
