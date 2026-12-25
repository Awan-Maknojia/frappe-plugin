#!/bin/bash
# Show whether a bench can be updated safely. Changes nothing.
#
#   check_update.sh BENCH
set -uo pipefail
bench=$(realpath "${1:?usage: check_update.sh BENCH}")
[ -f "$bench/sites/apps.txt" ] || { echo "ERROR $bench is not a bench"; exit 2; }
cd "$bench" || exit 2

app_state() {
	local app=$1 dir="apps/$1" branch remote new now state notes=""
	[ -e "$dir/.git" ] || { echo "BLOCK  $app: not a git repository, bench update would fail halfway"; return; }
	branch=$(git -C "$dir" branch --show-current)
	now=$(git -C "$dir" rev-parse HEAD)
	# bench pulls from "upstream" if there is one, else from the first remote
	remote=$(git -C "$dir" remote | grep -x upstream || git -C "$dir" remote | head -1)
	[ -n "$(git -C "$dir" status --porcelain)" ] && notes+=" unsaved-changes($(git -C "$dir" status --porcelain | wc -l))"
	if grep -qx "$app" sites/excluded_apps.txt 2>/dev/null; then echo "SKIP   $app ($branch): excluded from updates"; return; fi
	[ -z "$branch" ] && { echo "BLOCK  $app: not on a branch$notes"; return; }
	if [ -z "$remote" ]; then
		[ -n "$notes" ] && echo "BLOCK  $app ($branch): no remote$notes" || echo "SKIP   $app ($branch): no remote, cannot be pulled"
		return
	fi
	new=$(GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="ssh -oBatchMode=yes" timeout 40 git -C "$dir" ls-remote --heads "$remote" "refs/heads/$branch" 2>/dev/null)
	if [ $? -ne 0 ]; then echo "BLOCK  $app ($branch): cannot reach $remote (network or login)$notes"; return; fi
	new=${new%%[[:space:]]*}
	[ -z "$new" ] && { echo "BLOCK  $app ($branch): this branch does not exist on $remote$notes"; return; }
	if [ "$new" = "$now" ]; then state="latest"
	elif git -C "$dir" merge-base --is-ancestor "$new" HEAD 2>/dev/null; then state="local commits that are not pushed"
	else state="update available ${now:0:7} -> ${new:0:7}"; fi
	case "$branch" in develop) notes+=" develop-branch(can break)" ;; esac
	if [[ $notes == *unsaved* ]]; then echo "BLOCK  $app ($branch): $state$notes"
	elif [ "$state" = latest ]; then echo "OK     $app ($branch): latest$notes"
	else echo "UPDATE $app ($branch): $state$notes"; fi
}

echo "Bench $bench, frappe $(grep -oP '__version__ = "\K[^"]+' apps/frappe/frappe/__init__.py)"
for app in $(grep -v '^\s*$' sites/apps.txt); do app_state "$app" & done | sort
wait
echo "Sites that will be migrated: $(for c in sites/*/site_config.json; do basename "$(dirname "$c")"; done | tr '\n' ' ')"
[ -s sites/excluded_apps.txt ] && echo "Excluded from updates: $(tr '\n' ' ' <sites/excluded_apps.txt)"
python3 - <<'PY'
import json, socket
c = json.load(open("sites/common_site_config.json"))
if c.get("maintenance_mode"):
	print("WARN   maintenance mode is already on: an earlier update probably failed")
port = int(c.get("redis_cache", "redis://x:13000").rsplit(":", 1)[1].split("/")[0])
with socket.socket() as s:
	s.settimeout(2)
	up = s.connect_ex(("127.0.0.1", port)) == 0
print("OK     Redis is running" if up else "BLOCK  Redis is not running: migrate needs it, start the bench first")
PY
free=$(df -k --output=avail . | tail -1)
[ "$free" -gt 5242880 ] && echo "OK     $((free / 1048576)) GB free" || echo "BLOCK  less than 5 GB free"
