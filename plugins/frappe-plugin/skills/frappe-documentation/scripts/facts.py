#!/usr/bin/env python3
"""Collect the facts about a Frappe app, module or DocType from its files, to document it. Reads only.

usage: facts.py APP_FOLDER [--module "Name"] [--doctype "Name"]
"""

import argparse
import ast
import json
import re
from pathlib import Path

p = argparse.ArgumentParser(usage=__doc__)
p.add_argument("app")
p.add_argument("--module")
p.add_argument("--doctype")
args = p.parse_args()
app = Path(args.app).expanduser().resolve()
code = app / app.name
if not (code / "hooks.py").is_file():
	raise SystemExit(f"ERROR {app} is not a Frappe app")
modules = [m.strip() for m in (code / "modules.txt").read_text().splitlines() if m.strip()]
if args.module and args.module not in modules:
	raise SystemExit(f"ERROR no module '{args.module}'. Modules: {', '.join(modules)}")
EVENTS = {
	"validate", "before_save", "before_insert", "after_insert", "on_update", "before_submit", "on_submit", "on_cancel",
	"on_trash", "on_update_after_submit", "autoname",
}  # fmt: skip


def read(path):
	try:
		return json.loads(path.read_text())
	except (ValueError, OSError):
		return {}


def functions(path):
	"""Events with the methods they call, and functions the browser can call."""
	if not path.is_file():
		return [], []
	try:
		tree = ast.parse(path.read_text())
	except SyntaxError:
		return [], []
	events, browser = [], []
	for n in ast.walk(tree):
		if isinstance(n, ast.FunctionDef):
			if n.name in EVENTS and n.args.args and n.args.args[0].arg == "self":
				calls = [c.func.attr for c in ast.walk(n) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)]
				events.append(f"{n.name}: {', '.join(dict.fromkeys(c for c in calls if len(c) > 5)) or '-'}")
			if any("whitelist" in ast.dump(d) for d in n.decorator_list):
				browser.append(n.name)
	return events, browser


print(f"# App {app.name}\nModules: {', '.join(modules)}")
children, shown = {}, 0
found = [(f, read(f)) for f in sorted(code.glob("**/doctype/*/*.json")) if f.stem == f.parent.name]
for _, d in found:
	if d.get("istable"):
		children[d["name"]] = d
for path, d in found:
	if d.get("istable") or args.module and d.get("module") != args.module or args.doctype and d.get("name") != args.doctype:
		continue
	shown += 1
	kind = [k for k, flag in (("submittable", "is_submittable"), ("settings", "issingle"), ("tree", "is_tree")) if d.get(flag)]
	print(f"\n## {d['name']}  (module {d.get('module')}{', ' + ', '.join(kind) if kind else ''})")
	print(f"File: {path.relative_to(app)}\nNumbering: {d.get('autoname') or 'random'}")
	for title, data in [("Fields", d), *[(f"Table {f['label']}", children.get(f.get("options"), {})) for f in d.get("fields", []) if f["fieldtype"] == "Table"]]:
		print(f"{title}:")
		for f in data.get("fields", []):
			if f["fieldtype"] in ("Section Break", "Column Break", "Tab Break", "HTML") or f.get("hidden") or f["fieldname"] == "amended_from":
				continue
			notes = [n for n, flag in (("required", "reqd"), ("read only", "read_only")) if f.get(flag)]
			if f.get("options") and f["fieldtype"] in ("Link", "Table", "Select"):
				notes.append(("choices: " if f["fieldtype"] == "Select" else "to ") + f["options"].strip().replace("\n", " / ")[:150])
			for key in ("description", "depends_on", "fetch_from"):
				if f.get(key):
					notes.append(f"{key}: {f[key][:120]}")
			print(f"  - {f.get('label') or f['fieldname']} [{f['fieldtype']}]" + (f" ({'; '.join(notes)})" if notes else ""))
	print("Roles:")
	for r in d.get("permissions", []):
		can = [x for x in ("read", "write", "create", "submit", "cancel", "delete") if r.get(x)]
		print(f"  - {r['role']}: {', '.join(can)}{' (own only)' if r.get('if_owner') else ''}{' level ' + str(r['permlevel']) if r.get('permlevel') else ''}")
	events, browser = functions(path.with_suffix(".py"))
	if events:
		print("What the server does:\n  - " + "\n  - ".join(events))
	if browser:
		print(f"Actions: {', '.join(browser)}")
	script = path.with_suffix(".js")
	if script.is_file():
		buttons = re.findall(r"add_custom_button\(\s*__\(\s*[\"'`]([^\"'`]+)", script.read_text())
		if buttons:
			print(f"Buttons: {', '.join(dict.fromkeys(buttons))}")
if not shown:
	raise SystemExit("ERROR nothing found with these names")

if not args.doctype:
	folder = code / args.module.lower().replace(" ", "_").replace("-", "_") if args.module else code
	for kind in ("report", "page", "print_format", "workflow", "notification", "web_form", "workspace", "dashboard_chart"):
		names = sorted({read(f).get("name") or f.stem for f in folder.glob(f"**/{kind}/*/*.json") if f.stem == f.parent.name})
		if names:
			print(f"\n{kind.replace('_', ' ').title()}s: {', '.join(names)}")
	for f in sorted((code / "fixtures").glob("*.json")):
		data = read(f)
		print(f"\nFixture {f.stem}: {len(data)} entries" + (f" ({', '.join(str(x.get('name')) for x in data[:15])})" if data else ""))
	print("\nHooks:")
	wanted = {
		"doc_events", "scheduler_events", "override_doctype_class", "extend_doctype_class", "override_whitelisted_methods",
		"permission_query_conditions", "has_permission", "doctype_js", "required_apps", "website_route_rules",
	}  # fmt: skip
	source = (code / "hooks.py").read_text()
	for n in ast.parse(source).body:
		if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in wanted:
			print(ast.get_source_segment(source, n))
