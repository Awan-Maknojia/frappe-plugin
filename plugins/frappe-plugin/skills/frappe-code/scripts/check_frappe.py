#!/usr/bin/env python3
"""Find Frappe mistakes that ruff and eslint do not know about.

usage: check_frappe.py PATH [PATH ...]      exit code 1 when an ERROR is found
Silence one line with a reason:  # frappe-check: ignore - <why it is safe>
"""

import ast
import json
import os
import re
import sys
from pathlib import Path

SKIP = {"node_modules", "dist", ".git", "__pycache__", "boilerplate", "env"}
HOOKS = {
	"before_insert", "after_insert", "before_validate", "validate", "before_save", "on_update", "before_submit",
	"on_submit", "before_cancel", "on_cancel", "on_trash", "after_delete", "on_update_after_submit", "on_change",
}  # fmt: skip
PERMISSION_CALLS = {
	"has_permission", "check_permission", "only_for", "get_list", "get_roles", "raise_no_permission_to",
	"validate_and_sanitize_search_inputs", "get_permission_query_conditions",
}  # fmt: skip
WRITES = {"insert", "save", "submit", "cancel", "delete", "db_set", "set_value", "delete_doc", "set_single_value"}
IGNORE = "frappe-check: ignore"


def dotted(node):
	parts = []
	while isinstance(node, ast.Attribute):
		parts.append(node.attr)
		node = node.value
	parts.append(node.id if isinstance(node, ast.Name) else "?")
	return ".".join(reversed(parts))


def is_built_string(node):
	"""True for f-strings with values, "..".format(..), "a" % b and "a" + b."""
	if isinstance(node, ast.JoinedStr):
		return any(isinstance(part, ast.FormattedValue) for part in node.values)
	if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
		return isinstance(node.func.value, ast.Constant | ast.JoinedStr)
	return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod | ast.Add)


class PythonFile(ast.NodeVisitor):
	def __init__(self, path, report):
		self.path, self.report = path, report
		self.is_test = path.name.startswith("test_") or "tests" in path.parts
		self.is_patch = "patches" in path.parts
		self.loops = 0

	def visit_FunctionDef(self, node):
		whitelist = next(
			(d for d in node.decorator_list if dotted(d.func if isinstance(d, ast.Call) else d) == "frappe.whitelist"),
			None,
		)
		if whitelist is not None:
			self.check_endpoint(node, whitelist)
		if node.name in HOOKS and node.args.args and node.args.args[0].arg == "self":
			for call in (n for n in ast.walk(node) if isinstance(n, ast.Call)):
				if dotted(call.func) == "self.save":
					self.report("ERROR", call, f"self.save() inside {node.name} saves twice or loops; set the field or use db_set")
		loops, self.loops = self.loops, 0
		self.generic_visit(node)
		self.loops = loops

	def check_endpoint(self, node, whitelist):
		options = {k.arg: k.value for k in whitelist.keywords} if isinstance(whitelist, ast.Call) else {}
		calls = {dotted(n.func).split(".")[-1] for n in ast.walk(node) if isinstance(n, ast.Call)}
		skips = [n for n in ast.walk(node) if isinstance(n, ast.keyword) and n.arg == "ignore_permissions"]
		if (skips or "get_all" in calls) and not calls & PERMISSION_CALLS:
			what = "ignore_permissions" if skips else "frappe.get_all"
			self.report("WARN", node, f"{node.name}: callable from the browser, uses {what}, and shows no permission check")
		if calls & WRITES and "methods" not in options:
			self.report("WARN", node, f'{node.name}: changes data; use @frappe.whitelist(methods=["POST"])')
		if getattr(options.get("allow_guest"), "value", False):
			self.report("WARN", node, f"{node.name}: open to people who are not logged in; confirm that and add @rate_limit")
		args = [a for a in node.args.args if a.arg not in ("self", "cls")]
		if untyped := [a.arg for a in args if a.annotation is None]:
			self.report("WARN", node, f"{node.name}: no type hints on {', '.join(untyped)}; Frappe validates hinted arguments")

	visit_AsyncFunctionDef = visit_FunctionDef

	def visit_ClassDef(self, node):
		methods = {n.name: n for n in node.body if isinstance(n, ast.FunctionDef)}
		if not self.is_test and "on_submit" in methods and "on_cancel" not in methods:
			self.report("INFO", methods["on_submit"], f"{node.name}: on_submit without on_cancel; check that cancel undoes it")
		self.generic_visit(node)

	def loop(self, node):
		self.loops += 1
		self.generic_visit(node)
		self.loops -= 1

	visit_For = visit_While = loop

	def visit_ExceptHandler(self, node):
		broad = node.type is None or dotted(node.type) in ("Exception", "BaseException")
		if broad and all(isinstance(line, ast.Pass) for line in node.body):
			self.report("ERROR", node, "hides every error; catch the exact exception or call frappe.log_error")
		self.generic_visit(node)

	def visit_Call(self, node):
		name, first = dotted(node.func), node.args[0] if node.args else None
		if name == "frappe.db.commit" and not self.is_patch:
			self.report(
				"ERROR" if self.is_test else "WARN", node, "manual commit; Frappe commits at the end of the request or job"
			)
		if name in ("frappe.db.sql", "frappe.db.multisql") and first is not None and is_built_string(first):
			if len(node.args) > 1 or any(k.arg == "values" for k in node.keywords):
				self.report("WARN", node, "SQL text is partly built in Python; make sure no user input gets into it")
			else:
				self.report("ERROR", node, "SQL text is built from values (injection risk); use frappe.qb or %(name)s parameters")
		if name in ("frappe.throw", "frappe.msgprint") and first is not None:
			if isinstance(first, ast.Constant | ast.JoinedStr) or is_built_string(first) and not self.translated(first):
				self.report("WARN", node, f"{name} text is not translatable; wrap it in _()")
		if name in ("_", "frappe._") and first is not None and is_built_string(first):
			self.report("ERROR", node, 'values inside _() break translation; write _("... {0}").format(value)')
		if self.loops and not self.is_test and not self.is_patch:
			if name in ("frappe.db.get_value", "frappe.get_doc", "frappe.get_all", "frappe.db.sql", "frappe.get_list"):
				if not (name == "frappe.get_doc" and first is not None and isinstance(first, ast.Dict)):
					self.report("INFO", node, f"{name} inside a loop; fetch everything once before the loop if the list can grow")
		self.generic_visit(node)

	@staticmethod
	def translated(node):
		return any(isinstance(n, ast.Call) and dotted(n.func) in ("_", "frappe._") for n in ast.walk(node))


def check_js(text, add):
	for number, line in enumerate(text.splitlines(), 1):
		if re.search(r"\b__\(\s*`[^`]*\$\{", line):
			add("ERROR", number, 'values inside __() break translation; write __("... {0}", [value])')
		if re.search(r"frappe\.(msgprint|throw|show_alert)\(\s*[\"'`]", line):
			add("WARN", number, "message is not translatable; wrap it in __()")
		if re.search(r"async\s*:\s*false", line):
			add("ERROR", number, "async: false freezes the browser; use await or .then()")
		if re.search(r"\bcur_frm\b", line):
			add("WARN", number, "cur_frm may be another form; use the frm argument")
		if re.search(r"^\s*(console\.log|debugger)\b", line):
			add("WARN", number, "debug statement left behind")


def check_doctype(path, data, add):
	if data.get("istable"):
		return
	if not data.get("permissions") and not data.get("is_virtual"):
		add("WARN", 1, "DocType has no permissions: only Administrator can use it")
	controller = path.with_suffix(".py")
	if not controller.exists():
		add("ERROR", 1, f"controller {controller.name} is missing")
	if not (path.parent / f"test_{path.stem}.py").exists():
		add("WARN", 1, f"test_{path.stem}.py is missing")


def use_bench_python(root):
	"""v16 apps use Python 3.14 syntax, so parse with the Python of the bench the code belongs to."""
	for folder in Path(root).resolve().parents:
		python = folder / "env/bin/python"
		if python.exists():
			if Path(sys.prefix) != folder / "env" and not os.environ.get("FRAPPE_CHECK_CHILD"):
				os.environ["FRAPPE_CHECK_CHILD"] = "1"
				os.execv(python, [str(python), *sys.argv])
			return


def main(roots):
	found = {"ERROR": 0, "WARN": 0, "INFO": 0}
	for root in map(Path, roots):
		if not root.exists():
			sys.exit(f"{root} does not exist")
		files = [root] if root.is_file() else sorted(root.rglob("*"))
		for path in files:
			if path.suffix not in (".py", ".js", ".json") or SKIP & set(path.parts) or path.name.endswith(".min.js"):
				continue
			text = path.read_text(errors="replace")
			lines = text.splitlines()

			def add(level, number, message, path=path, lines=lines):
				near = lines[max(number - 2, 0) : number]
				if not any(IGNORE in line for line in near):
					found[level] += 1
					print(f"{level:<5} {path}:{number}  {message}")

			if path.suffix == ".py":
				try:
					tree = ast.parse(text)
				except SyntaxError as e:
					add("ERROR", e.lineno or 1, f"syntax error: {e.msg}")
					continue
				PythonFile(path, lambda level, node, message, add=add: add(level, node.lineno, message)).visit(tree)
			elif path.suffix == ".js":
				check_js(text, add)
			elif path.parent.parent.name == "doctype" and path.stem == path.parent.name:
				try:
					check_doctype(path, json.loads(text), add)
				except ValueError as e:
					add("ERROR", 1, f"broken JSON: {e}")
	print(", ".join(f"{count} {level}" for level, count in found.items()))
	return 1 if found["ERROR"] else 0


if __name__ == "__main__":
	if len(sys.argv) < 2:
		sys.exit(__doc__)
	use_bench_python(sys.argv[1])
	sys.exit(main(sys.argv[1:]))
