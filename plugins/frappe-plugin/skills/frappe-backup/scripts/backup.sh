#!/bin/bash
# Back up Frappe sites with their files into dated folders, and prove that each backup can be read.
#
#   backup.sh BENCH [--to FOLDER] [SITE ...]      no SITE = every site; default folder ~/frappe-backups
#
# Exit code 0 only when every site was backed up and checked. Never deletes anything in FOLDER.
set -uo pipefail
export PATH="$HOME/.local/bin:$PATH"
umask 077 # backups hold passwords and client data

bench=$(realpath "${1:?usage: backup.sh BENCH [--to FOLDER] [SITE ...]}"); shift
to="$HOME/frappe-backups"
[ "${1:-}" = "--to" ] && { to=${2:?folder missing}; shift 2; }
[ -f "$bench/sites/apps.txt" ] || { echo "ERROR $bench is not a bench"; exit 2; }
mkdir -p "$to" && to=$(realpath "$to") || exit 2
cd "$bench" || exit 2
sites=("$@")
[ $# -eq 0 ] && for config in sites/*/site_config.json; do sites+=("$(basename "$(dirname "$config")")"); done

check() { # prints what is wrong with the backup in folder $1; silent when it is good
	local db conf tar found=0
	db=$(find "$1" -name '*-database*.sql.gz' | head -1)
	conf=$(find "$1" -name '*-site_config_backup*.json' | head -1)
	[ -s "$db" ] || { echo "no database file"; return; }
	[ -s "$conf" ] || echo "no site config"
	if [[ $db == *-enc.sql.gz ]]; then
		[[ $(file -b "$db") == *AES* || $(file -b "$db") == *encrypted* ]] || echo "database file is not a valid encrypted file"
		return
	fi
	gzip -t "$db" 2>/dev/null || { echo "database file is damaged"; return; }
	zcat "$db" | tail -c 300 | grep -q "Dump completed" || echo "database file stops before the end"
	[ "$(zgrep -c '^CREATE TABLE' "$db")" -gt 0 ] || echo "database file has no tables"
	python3 -c 'import json,sys; json.load(open(sys.argv[1]))["db_name"]' "$conf" 2>/dev/null || echo "site config is not readable"
	for tar in "$1"/*files*.t*; do
		[ -e "$tar" ] || continue
		found=$((found + 1))
		# A complete tar ends with empty blocks; tar itself does not always complain when they are missing
		if ! tar -tf "$tar" >/dev/null 2>&1 || { [[ $tar == *.tar ]] && [ "$(tail -c 1024 "$tar" | tr -d '\0' | wc -c)" -ne 0 ]; }; then
			echo "$(basename "$tar") is damaged"
		fi
	done
	[ $found -eq 2 ] || echo "expected public and private files, found $found"
}

failed=0
for site in "${sites[@]}"; do
	[ -f "sites/$site/site_config.json" ] || { echo "FAIL $site: no such site"; failed=1; continue; }
	need=$(du -sk "sites/$site/public/files" "sites/$site/private/files" 2>/dev/null | awk '{s+=$1} END {print s+524288}')
	[ "$(df -k --output=avail "$to" | tail -1)" -gt "$need" ] || { echo "FAIL $site: not enough disk space in $to"; failed=1; continue; }
	folder="$to/$(basename "$bench")/$site/$(date +%Y-%m-%d_%H%M%S)"
	mkdir -p "$folder"
	if ! bench --site "$site" backup --with-files --backup-path "$folder" >"$folder/backup.log" 2>&1; then
		echo "FAIL $site: $(grep -v '^$' "$folder/backup.log" | tail -1)"; failed=1; continue
	fi
	problems=$(check "$folder")
	if [ -n "$problems" ]; then
		echo "FAIL $site: ${problems//$'\n'/; }"; failed=1; continue
	fi
	for app in apps/*/; do
		[ -e "$app/.git" ] && echo "$(basename "$app") $(git -C "$app" rev-parse HEAD) $(git -C "$app" branch --show-current)"
	done >"$folder/apps.txt"
	(cd "$folder" && sha256sum -- *.gz *.tar *.tgz *.json 2>/dev/null >SHA256SUMS)
	note=""
	compgen -G "$folder/*-enc.*" >/dev/null && note=" (encrypted: useless without the site's backup_encryption_key)"
	echo "OK   $site $(du -sh "$folder" | cut -f1) $folder$note"
done
echo "All backups: $(du -sh "$to" | cut -f1) in $to, $(df -h --output=avail "$to" | tail -1 | tr -d ' ') free"
exit $failed
