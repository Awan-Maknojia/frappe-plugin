#!/usr/bin/env python3
"""Look for security problems in Frappe apps. Reads files only.

usage: scan.py PATH [PATH ...] [--all]        PATH is an app folder; --all also shows LOW

Every line is a suspicion to be checked by reading the code, not a verdict.
Silence a checked line with a reason:  # security-ok: <why>
"""

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKIP = {"node_modules", "dist", ".git", "__pycache__", "env", "tests", "test"}
LEVELS = ("HIGH", "MEDIUM", "LOW")
CHECKS = {
	"has_permission", "check_permission", "only_for", "get_list", "get_roles", "raise_no_permission_to", "get_mapped_doc",
}  # fmt: skip
WRITES = {"insert", "save", "submit", "cancel", "delete", "db_set", "set_value", "delete_doc", "rename_doc", "set_single_value"}
SHELL = {"os.system", "os.popen", "subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_output"}
HTTP = re.compile(r"^requests\.(get|post|put|delete|patch|request|head)$|^frappe\.make_(get|post)_request$|make_(get|post)_request$")
SECRET = re.compile(
	r"""(?i)\b(\w*(?:password|passwd|secret|api_?key|token|private_key)\w*)["']?\s*[:=]\s*["']([^"'\s{}<>%$]{8,})["']"""
)
KNOWN_KEY = re.compile(r"AKIA[0-9A-Z]{16}|sk_live_\w{16,}|gh[pousr]_\w{30,}|-----BEGIN [A-Z ]*PRIVATE KEY|AIza[\w-]{35}|xox[bap]-[\w-]{10,}")
found = []


def dotted(node):
	parts = []
	while isinstance(node, ast.Attribute):
		parts.append(node.attr)
		node = node.value
	parts.append(node.id if isinstance(node, ast.Name) else "?")
	return ".".join(reversed(parts))


def names(node):
	return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def built(node):
	if isinstance(node, ast.JoinedStr):
		return any(isinstance(v, ast.FormattedValue) for v in node.values)
	if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
		return True
	return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod | ast.Add) and not isinstance(node.right, ast.Constant)


class Scan(ast.NodeVisitor):
	def __init__(self, add):
		self.add, self.inputs, self.endpoint = add, set(), None

	def visit_FunctionDef(self, node):
		mark = next((d for d in node.decorator_list if dotted(d.func if isinstance(d, ast.Call) else d) == "frappe.whitelist"), None)
		before = self.inputs, self.endpoint
		if mark is not None:
			self.inputs = {a.arg for a in [*node.args.args, *node.args.kwonlyargs] if a.arg not in ("self", "cls")}
			if node.args.kwarg:
				self.inputs.add(node.args.kwarg.arg)
			# follow simple assignments, so that  sql = f"... {name}"  is still seen as input
			for _ in range(2):
				for n in ast.walk(node):
					if isinstance(n, ast.Assign) and names(n.value) & self.inputs:
						self.inputs |= {t.id for t in n.targets if isinstance(t, ast.Name)}
			self.endpoint = node.name
			self.check_endpoint(node, mark)
		self.generic_visit(node)
		self.inputs, self.endpoint = before

	def check_endpoint(self, node, mark):
		options = {k.arg: k.value for k in mark.keywords} if isinstance(mark, ast.Call) else {}
		guest = getattr(options.get("allow_guest"), "value", False)
		calls = [dotted(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)]
		last = {c.split(".")[-1] for c in calls}
		skip = any(isinstance(n, ast.keyword) and n.arg == "ignore_permissions" and getattr(n.value, "value", 1) for n in ast.walk(node))
		# only doc.flags.ignore_permissions works; doc.ignore_permissions = True does nothing
		skip = skip or any(isinstance(n, ast.Attribute) and n.attr == "ignore_permissions" and isinstance(n.ctx, ast.Store) and dotted(n).endswith("flags.ignore_permissions") for n in ast.walk(node))
		writes = bool(last & WRITES)
		raw = {"get_all", "get_value", "sql", "get_doc", "get_cached_doc", "get_cached_value"} & last or any("qb." in c for c in calls)
		checked = bool(last & CHECKS) or "session" in ast.dump(node)
		checked = checked or any(re.search(r"permission|permitted|access|guard|authori[sz]e|allowed", c) for c in last)
		method = bool(node.args.args) and node.args.args[0].arg == "self"
		who = "everyone who can read the document" if method else "any logged-in user, also a customer on the portal,"
		direct = bool(last & {"set_value", "db_set", "set_single_value"})  # these never check permissions
		if guest and writes and not (skip or direct):
			self.add("MEDIUM", node, f"{node.name}: open to everybody without login and tries to change data; Frappe checks the role, confirm it")
		elif guest and (skip or writes):
			self.add("HIGH", node, f"{node.name}: open to everybody without login and " + ("skips permissions" if skip else "changes data"))
		elif guest and raw:
			self.add("MEDIUM", node, f"{node.name}: open to everybody without login and reads the database; what can a stranger see?")
		elif guest:
			self.add("LOW", node, f"{node.name}: open to everybody without login")
		if not guest and not checked and self.inputs:
			if skip:
				self.add("HIGH", node, f"{node.name}: {who} can call it; it skips permissions without a check")
			elif "set_value" in last or "sql" in last and writes:
				self.add("HIGH", node, f"{node.name}: writes with frappe.db without a permission check")
			elif raw:
				self.add("MEDIUM", node, f"{node.name}: reads without a permission check")
		if guest and "rate_limit" not in {dotted(d.func if isinstance(d, ast.Call) else d).split(".")[-1] for d in node.decorator_list}:
			self.add("LOW", node, f"{node.name}: open to everybody and has no @rate_limit")
		if writes and "methods" not in options:
			self.add("LOW", node, f"{node.name}: changes data and also accepts GET; add methods=['POST']")

	def visit_Call(self, node):
		name, first = dotted(node.func), node.args[0] if node.args else None
		used = names(node) & self.inputs
		where = f" with input from the browser ({', '.join(sorted(used))})" if used else ""
		if name in ("frappe.db.sql", "frappe.db.multisql", "frappe.db.sql_list", "frappe.db.sql_ddl") and first is not None:
			text_input = names(first) & self.inputs
			if text_input:
				self.add("HIGH", node, f"SQL text contains input from the browser ({', '.join(sorted(text_input))})")
			elif built(first) and "escape" not in ast.dump(first):
				self.add("MEDIUM", node, "SQL text is built in Python; follow where the values come from")
		elif name in ("eval", "exec", "pickle.loads", "pickle.load", "yaml.load", "marshal.loads"):
			self.add("HIGH", node, f"{name}() can run any code{where}")
		elif name.endswith("safe_eval") and used:
			self.add("MEDIUM", node, f"safe_eval{where}")
		elif name in SHELL:
			shell = any(k.arg == "shell" and getattr(k.value, "value", False) for k in node.keywords)
			if used or name in ("os.system", "os.popen") or shell:
				self.add("HIGH" if used else "MEDIUM", node, f"runs a shell command{where}")
		elif name == "open" and used:
			self.add("HIGH", node, f"opens a file{where}; ../ can reach other files")
		elif HTTP.search(name):
			if first is not None and names(first) & self.inputs:
				self.add("HIGH", node, f"calls an address chosen by the browser{where}; it can reach internal servers")
			if any(k.arg == "verify" and getattr(k.value, "value", True) is False for k in node.keywords):
				self.add("MEDIUM", node, "certificate check is off (verify=False)")
			if name.startswith("requests.") and not any(k.arg == "timeout" for k in node.keywords):
				self.add("LOW", node, "no timeout; a slow server blocks a worker")
		elif name in ("frappe.get_attr", "importlib.import_module") and used:
			self.add("HIGH", node, f"{name}{where} can run any function")
		elif name.endswith("log_error") or name.startswith(("frappe.logger", "logger.")):
			if any(re.search(r"(?i)password|secret|token", n) for n in names(node)):
				self.add("MEDIUM", node, "a password or token may end up in the log")
		self.generic_visit(node)


def text_checks(path, lines, add):
	for number, line in enumerate(lines, 1):
		if KNOWN_KEY.search(line):
			add("HIGH", number, "a real key or private key is in the code; it must be replaced, deleting it is not enough")
		elif (m := SECRET.search(line)) and not re.search(r"(?i)example|your|xxx|test|dummy|placeholder|fieldname|label|_\(", line):
			add("HIGH", number, f"'{m[1]}' looks like a password or key in the code")
		if path.suffix in (".js", ".vue", ".ts"):
			if re.search(r"\.(html|append|prepend)\(\s*`[^`]*\$\{(?![^}]*(escape|__\())", line) or "innerHTML" in line and "${" in line:
				add("MEDIUM", number, "puts data into the page as HTML; use frappe.utils.escape_html")
			if "v-html" in line:
				add("MEDIUM", number, "v-html shows data as HTML; is it cleaned?")
			if re.search(r"\beval\(", line):
				add("HIGH", number, "eval() in the browser")
		if path.suffix == ".html" and re.search(r"\{\{[^}]*\|\s*safe\b", line):
			add("LOW", number, "'| safe' shows data as HTML; is it cleaned?")


def doctype_checks(data, add):
	if data.get("doctype") != "DocType" or data.get("istable"):
		return
	for rule in data.get("permissions", []):
		role, can = rule.get("role"), [p for p in ("read", "write", "create", "delete", "submit") if rule.get(p)]
		if role == "Guest" and can:
			add("HIGH", 1, f"{data['name']}: people without login can {', '.join(can)}")
		elif role == "All" and set(can) & {"write", "create", "delete"} and not rule.get("if_owner"):
			add("MEDIUM", 1, f"{data['name']}: every logged-in user can {', '.join(can)}")
	for field in data.get("fields", []):
		if field.get("fieldtype") in ("Data", "Small Text", "Text", "Long Text") and re.search(
			r"(?i)password|secret|api_key|access_token|private_key", field.get("fieldname", "")
		):
			add("HIGH", 1, f"{data['name']}.{field['fieldname']} is stored as plain text; use fieldtype Password")


def hooks_checks(tree, add):
	values = {t.id: n for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
	keys = lambda k: {c.value for c in getattr(values[k].value, "keys", []) if isinstance(c, ast.Constant)} if k in values else set()
	for doctype in sorted(keys("permission_query_conditions") - keys("has_permission")):
		line = values["permission_query_conditions"].lineno
		add("HIGH", line, f"{doctype}: hidden in the list but without has_permission, so it still opens by its address")


def main():
	show_all, roots = "--all" in sys.argv, [a for a in sys.argv[1:] if not a.startswith("--")]
	if not roots:
		sys.exit(__doc__)
	for root in roots:
		if not Path(root).exists():
			sys.exit(f"{root} does not exist")
	# v16 apps can use Python 3.14 syntax: use the Python of the bench
	for folder in Path(roots[0]).resolve().parents:
		python = folder / "env/bin/python"
		if python.exists():
			if Path(sys.prefix) != folder / "env" and not os.environ.get("FRAPPE_SCAN_CHILD"):
				os.environ["FRAPPE_SCAN_CHILD"] = "1"
				os.execv(python, [str(python), *sys.argv])
			break
	files = endpoints = 0
	for root in map(Path, roots):
		if (root / ".git").exists():
			tracked = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True, text=True).stdout.splitlines()
			for name in tracked:
				if re.search(r"(^|/)(\.env|site_config\.json|id_rsa|.*\.(pem|key|p12|sql|sql\.gz))$", name):
					found.append(("HIGH", f"{root / name}:1", "secret or database file is saved in Git"))
		for path in [root] if root.is_file() else sorted(root.rglob("*")):
			if path.suffix not in (".py", ".js", ".ts", ".vue", ".html", ".json") or SKIP & set(path.parts) or not path.is_file():
				continue
			if path.name.startswith("test_") or path.name.endswith((".min.js", "package-lock.json")) or path.stat().st_size > 1_500_000:
				continue
			files += 1
			text = path.read_text(errors="replace")
			lines = text.splitlines()

			def add(level, at, message, path=path, lines=lines):
				number = at if isinstance(at, int) else at.lineno
				if not any("security-ok:" in line for line in lines[max(number - 2, 0) : number]):
					found.append((level, f"{path}:{number}", message))

			if path.suffix == ".json":
				if path.parent.parent.name == "doctype" and path.stem == path.parent.name:
					try:
						doctype_checks(json.loads(text), add)
					except ValueError:
						add("LOW", 1, "broken JSON")
				continue
			text_checks(path, lines, add)
			if path.suffix == ".py":
				try:
					tree = ast.parse(text)
				except SyntaxError as e:
					add("LOW", e.lineno or 1, f"could not be read: {e.msg}")
					continue
				endpoints += text.count("@frappe.whitelist")
				Scan(add).visit(tree)
				if path.name == "hooks.py":
					hooks_checks(tree, add)
	for level in LEVELS if show_all else LEVELS[:2]:
		for item in sorted({f for f in found if f[0] == level}, key=lambda f: f[1]):
			print(f"{item[0]:<6} {item[1]}  {item[2]}")
	counts = ", ".join(f"{len({f for f in found if f[0] == level})} {level}" for level in LEVELS)
	print(f"\n{files} files, {endpoints} browser functions: {counts}" + ("" if show_all else "  (--all shows LOW)"))


main()
