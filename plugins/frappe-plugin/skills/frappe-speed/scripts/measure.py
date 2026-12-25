#!/usr/bin/env python3
"""Measure a report, list, document or function of a Frappe site, and show where the time goes.

usage: measure.py BENCH SITE [--user USER] [--times 5] [--explain] [--allow-writes]  and one of
         --report "Name" [--filters '{"company": "X"}']
         --list "DocType" [--filters '{...}']
         --doc "DocType" NAME
         --call app.module.function [--kwargs '{...}']

The database is opened read-only, so nothing can be changed. A function that must write needs --allow-writes, for a
test site only; its changes are rolled back, but mails, files and calls to other systems are not.
"""

import argparse
import collections
import cProfile
import json
import os
import pstats
import re
import statistics
import sys
import time
from pathlib import Path

p = argparse.ArgumentParser(usage=__doc__)
p.add_argument("bench")
p.add_argument("site")
p.add_argument("--user", default="Administrator")
p.add_argument("--times", type=int, default=5)
p.add_argument("--explain", action="store_true")
p.add_argument("--allow-writes", action="store_true")
p.add_argument("--report")
p.add_argument("--list")
p.add_argument("--doc", nargs=2)
p.add_argument("--call")
p.add_argument("--filters", default="{}")
p.add_argument("--kwargs", default="{}")
args = p.parse_args()
if sum(bool(x) for x in (args.report, args.list, args.doc, args.call)) != 1:
	p.error("give exactly one of --report, --list, --doc, --call")
bench = Path(args.bench).expanduser().resolve()
if Path(sys.prefix) != bench / "env":
	os.execv(bench / "env/bin/python", [str(bench / "env/bin/python"), os.path.abspath(__file__), str(bench), *sys.argv[2:]])
os.chdir(bench / "sites")

import frappe  # noqa: E402

queries = []


def watch(db):
	original = db.sql

	def sql(query, *a, **k):
		start = time.perf_counter()
		try:
			return original(query, *a, **k)
		finally:
			queries.append((str(query), time.perf_counter() - start, caller(), a[0] if a else k.get("values")))

	db.sql = sql


def caller():
	"""The nearest line outside of the framework, or else inside it."""
	frame, inside = sys._getframe(2), None
	while frame:
		name = frame.f_code.co_filename
		if "/apps/" in name:
			place = f"{name.split('/apps/', 1)[1].split('/', 1)[1]}:{frame.f_lineno}"
			if "/apps/frappe/" not in name:
				return place
			if not inside and "/database/" not in name and "query_builder" not in name:
				inside = place
		frame = frame.f_back
	return inside or "?"


def shape(query):
	"""The same query with other values has the same shape."""
	query = re.sub(r"'(?:[^'\\]|\\.)*'|\b\d+(\.\d+)?\b|%\(\w+\)s|%s", "?", query)
	return re.sub(r"\(\s*\?(\s*,\s*\?)*\s*\)", "(?)", re.sub(r"\s+", " ", query)).strip()


def run():
	filters = frappe._dict(json.loads(args.filters))
	if args.report:
		result = frappe.get_attr("frappe.desk.query_report.run")(args.report, filters=filters, ignore_prepared_report=True)
		return f"{len(result.get('result') or [])} rows"
	if args.list:
		meta = frappe.get_meta(args.list)
		fields = ["name", *[f.fieldname for f in meta.fields if f.in_list_view and f.fieldtype not in ("Table", "Table MultiSelect")]]
		return f"{len(frappe.get_list(args.list, filters=filters, fields=fields, order_by='creation desc', limit=20))} rows"
	if args.doc:
		doc = frappe.get_doc(*args.doc)
		doc.check_permission("read")
		doc.run_method("onload")
		return f"{sum(len(doc.get(t.fieldname) or []) for t in doc.meta.get_table_fields())} child rows"
	value = frappe.get_attr(args.call)(**json.loads(args.kwargs))
	return f"{len(value)} items" if hasattr(value, "__len__") else type(value).__name__


def begin():
	frappe.db.rollback()
	if not args.allow_writes:
		frappe.db.sql("START TRANSACTION READ ONLY")
	queries.clear()


frappe.init(args.site)
frappe.connect()
if not args.allow_writes:
	frappe.flags.read_only = True
	frappe.db.commit = lambda *a, **k: None
else:
	frappe.db.commit = lambda *a, **k: print("note: the code calls commit(); ignored for the measurement")
frappe.set_user(args.user)
watch(frappe.db)
times = []
try:
	begin()
	start = time.perf_counter()
	result = run()
	first = time.perf_counter() - start
	for _ in range(args.times):
		begin()
		start = time.perf_counter()
		result = run()
		times.append(time.perf_counter() - start)
	seen = list(queries)
	begin()
	profile = cProfile.Profile()
	profile.runcall(run)
except Exception as e:
	if "READ ONLY" in str(e).upper() or "read-only" in str(e).lower() or type(e).__name__ == "InReadOnlyMode":
		sys.exit("STOPPED: it wants to write. Nothing was changed. On a test site, use --allow-writes.")
	raise
finally:
	frappe.db.rollback()

sql_time = sum(q[1] for q in seen)
print(f"{result} as {args.user}")
print(f"first run {first * 1000:.0f} ms, then {statistics.median(times) * 1000:.0f} ms (middle of {args.times}, {min(times) * 1000:.0f} to {max(times) * 1000:.0f})")
print(f"{len(seen)} queries, {sql_time * 1000:.0f} ms in the database\n")

groups = collections.defaultdict(list)
for query, seconds, place, values in seen:
	groups[shape(query)].append((seconds, place, query, values))
print("Same query again and again (a query inside a loop):")
repeated = sorted((g for g in groups.items() if len(g[1]) >= 5), key=lambda g: -len(g[1]))[:5]
for text, items in repeated:
	print(f"  {len(items)}x, {sum(i[0] for i in items) * 1000:.0f} ms, {items[0][1]}\n      {text[:170]}")
print("" if repeated else "  none\n", end="")
print("\nSlowest queries:")
for text, items in sorted(groups.items(), key=lambda g: -max(i[0] for i in g[1]))[:5]:
	seconds, place, query, values = max(items, key=lambda i: i[0])
	print(f"  {seconds * 1000:.1f} ms, {place}\n      {text[:170]}")
	if args.explain and query.lstrip().lower().startswith("select"):
		for row in frappe.db.sql("EXPLAIN " + query, **({"values": values} if values else {}), as_dict=True):
			warn = "  <- reads the whole table" if row.type == "ALL" and int(row.rows or 0) > 1000 else ""
			print(f"        {row.table}: key {row.key or 'NONE'}, about {row.rows} rows{warn}")
print("\nSlowest functions of the custom apps (time including what they call):")
stats = pstats.Stats(profile).stats
own = [
	(total, calls, f"{file.split('/apps/', 1)[1].split('/', 1)[1]}:{line} {name}")
	for (file, line, name), (_, calls, _, total, _) in stats.items()
	if "/apps/" in file and "/apps/frappe/" not in file
]
for total, calls, name in sorted(own, reverse=True)[:6]:
	print(f"  {total * 1000:.0f} ms, called {calls}x, {name}")
if not own:
	print("  none")
