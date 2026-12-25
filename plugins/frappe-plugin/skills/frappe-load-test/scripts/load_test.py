#!/usr/bin/env python3
"""Simulate many real Frappe users over HTTP and check that no data goes wrong.

  setup   create N users with API keys on a marked test site   (bench env python, cwd = sites/)
  run     every user creates, reads, updates, lists, collides  (any python3)
  verify  compare what the database holds with what users saw  (bench env python, cwd = sites/)

Only works on a site whose own site_config.json has  "load_test_site": 1  and  "mute_emails": 1.
"""

import argparse
import http.client
import json
import os
import re
import sys
import threading
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from urllib.parse import quote, urlencode, urlsplit

DOMAIN = "loadtest.invalid"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


# ---------------------------------------------------------------- site side


def connect(site):
	path = os.path.join(site, "site_config.json")
	if not os.path.exists(path):
		sys.exit(f"{path} not found. Run this from the bench's sites/ folder.")
	with open(path) as f:
		config = json.load(f)
	missing = [key for key in ("load_test_site", "mute_emails") if not config.get(key)]
	if missing:
		sys.exit(
			f"REFUSED: {site} is not marked as a test site (missing in its site_config.json: {', '.join(missing)}).\n"
			"Never mark a site that holds real data. Create a throwaway site instead."
		)
	import frappe

	frappe.init(site)
	frappe.connect()
	return frappe


def email_of(n):
	return f"user{n:05d}@{DOMAIN}"


def make_users(site, numbers, roles):
	frappe = connect(site)
	frappe.local.conf.throttle_user_limit = 10**6
	frappe.local.conf.max_queued_jobs = 10**6
	from frappe.utils.password import set_encrypted_password

	def make_user(n):
		email = email_of(n)
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": f"Load {n}",
					"send_welcome_email": 0,
					"roles": [{"role": role} for role in roles],
				}
			).insert(ignore_permissions=True)
		else:
			user = frappe.get_doc("User", email)
			if set(roles) - {row.role for row in user.roles}:
				user.add_roles(*roles)
		key, secret = uuid.uuid4().hex[:15], uuid.uuid4().hex[:15]
		frappe.db.set_value("User", email, "api_key", key)
		set_encrypted_password("User", email, secret, "api_secret")
		frappe.db.commit()
		return {"user": email, "auth": f"token {key}:{secret}"}

	made = []
	for n in numbers:
		for attempt in range(10):
			try:
				made.append(make_user(n))
				break
			except frappe.QueryDeadlockError:  # the setup processes can block each other
				frappe.db.rollback()
				if attempt == 9:
					raise
				time.sleep(0.05 * (attempt + 1))
	frappe.destroy()
	return made


def setup(args, scenario):
	frappe = connect(args.site)
	for role in scenario["roles"]:
		if not frappe.db.exists("Role", role):
			sys.exit(f"Role {role!r} does not exist on {args.site}")
	# The encryption key is written to site_config.json on first use: do it once, before the workers race for it.
	from frappe.utils.password import get_encryption_key

	get_encryption_key()
	frappe.destroy()

	jobs = min(4, os.cpu_count() or 1)
	with ProcessPoolExecutor(jobs) as pool:
		parts = pool.map(
			make_users,
			[args.site] * jobs,
			[range(i, args.users, jobs) for i in range(jobs)],
			[scenario["roles"]] * jobs,
		)
		users = sorted((user for part in parts for user in part), key=lambda user: user["user"])
	frappe = connect(args.site)
	frappe.clear_cache()
	frappe.destroy()
	fd = os.open(args.state, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
	with os.fdopen(fd, "w") as f:
		json.dump({"site": args.site, "users": users}, f)
	print(f"{len(users)} users ready on {args.site}")


def error_log(frappe, started, scenario):
	"""Errors logged since the run started, without the refusals that the run provokes on purpose."""
	from datetime import UTC, datetime

	from frappe.deferred_insert import save_to_db
	from frappe.utils import convert_utc_to_system_timezone

	save_to_db()  # v16 keeps errors in Redis first
	frappe.db.commit()
	since = convert_utc_to_system_timezone(datetime.fromtimestamp(started, UTC).replace(tzinfo=None))
	on_purpose = ["TimestampMismatchError", "PermissionError", "QueryDeadlockError", "Record has changed since"]
	if scenario.get("once_method"):
		on_purpose.append(scenario["once_method"])
	found = Counter()
	for row in frappe.get_all(
		"Error Log",
		filters={"creation": (">=", since.replace(tzinfo=None))},
		fields=["method", "error"],
		limit_page_length=0,
	):
		if not any(word in f"{row.method} {row.error}" for word in on_purpose):
			found[row.method] += 1
	return [f"Error Log x{count}: {title}" for title, count in found.items()]


def verify(args, scenario):
	with open(args.state) as f:
		state = json.load(f)
	result = state.get("result") or sys.exit("Nothing to verify: use 'run' first")
	frappe = connect(state["site"])
	doctype, field = scenario["doctype"], scenario["text_field"]
	rows = {
		row.name: row
		for row in frappe.get_all(
			doctype,
			filters={field: ("like", f"{result['run']}%")},
			fields=["name", "owner", field],
			limit_page_length=0,
		)
	}
	problems = []
	for name, (owner, text) in result["docs"].items():
		row = rows.pop(name, None)
		if not row:
			problems.append(f"{name}: user was told it was saved, but it is not in the database")
		elif row.owner != owner:
			problems.append(f"{name}: owner is {row.owner}, expected {owner}")
		elif row[field] != text:
			problems.append(f"{name}: {field} is {row[field]!r}, user last saved {text!r}")
	problems += [f"{name}: in the database, but no user was told it was created" for name in rows]
	problems += error_log(frappe, result["started"], scenario)
	frappe.destroy()
	print(f"verify: {len(result['docs'])} saved documents compared with the database")
	finish(problems)


# ---------------------------------------------------------------- user side


class Client:
	def __init__(self, base, site, timeout):
		url = urlsplit(base)
		if url.hostname not in LOCAL_HOSTS:
			sys.exit("REFUSED: only a server on this machine can be load tested")
		self.address, self.site, self.timeout = (url.hostname, url.port or 80), site, timeout
		self.lock, self.times, self.statuses = threading.Lock(), defaultdict(list), Counter()

	def call(self, step, user, method, path, data=None):
		headers = {
			"Authorization": user["auth"],
			"X-Frappe-Site-Name": self.site,
			"Accept": "application/json",
			"Content-Type": "application/json",
		}
		start = time.perf_counter()
		try:
			conn = http.client.HTTPConnection(*self.address, timeout=self.timeout)
			conn.request(method, path, json.dumps(data) if data is not None else None, headers)
			response = conn.getresponse()
			status, text = response.status, response.read().decode(errors="replace")
			conn.close()
		except (OSError, http.client.HTTPException) as e:
			status, text = 0, f"{type(e).__name__}: {e}"
		took = time.perf_counter() - start
		try:
			body = json.loads(text)
		except ValueError:
			body = {"exception": text[:300]}
		with self.lock:
			self.times[step].append(took)
			self.statuses[step, status] += 1
		return status, body


def fill(value, **names):
	"""Replace {run} and {n} inside a scenario payload."""
	if isinstance(value, str):
		for key, text in names.items():
			value = value.replace("{" + key + "}", str(text))
		return value
	if isinstance(value, list):
		return [fill(item, **names) for item in value]
	if isinstance(value, dict):
		return {key: fill(item, **names) for key, item in value.items()}
	return value


def is_busy(status, body):
	"""The database refused the save because someone else saved at the same moment. Nothing was written."""
	return status >= 500 and any(word in json.dumps(body) for word in ("QueryDeadlockError", "QueryTimeoutError"))


def reason(body):
	return str(body.get("exception") or body.get("exc_type") or body.get("errors") or body)[:200]


class Run:
	def __init__(self, client, scenario, users, run):
		self.client, self.scenario, self.users, self.run = client, scenario, users, run
		self.base = "/api/resource/" + quote(scenario["doctype"])
		self.field = scenario["text_field"]
		self.lock, self.docs, self.problems = threading.Lock(), {}, []
		self.writes = self.busy = 0

	def problem(self, text):
		with self.lock:
			self.problems.append(text)

	def expect(self, step, status, body, allowed=(200,)):
		if status in allowed:
			return True
		self.problem(f"{step}: HTTP {status}, expected {'/'.join(map(str, allowed))}: {reason(body)}")
		return False

	def write(self, step, user, method, path, data):
		"""Save like a person: when the site says it is busy, click Save again, at most 5 times."""
		for attempt in range(6):
			status, body = self.client.call(step, user, method, path, data)
			busy = is_busy(status, body)
			with self.lock:
				self.writes += 1
				self.busy += busy
			if not busy:
				break
			time.sleep(0.1 * (attempt + 1))
		return status, body

	def create(self, user, n):
		status, body = self.write(
			"create", user, "POST", self.base, fill(self.scenario["create"], run=self.run, n=n)
		)
		if not self.expect("create", status, body):
			return None
		doc = body["data"]
		with self.lock:
			if doc["name"] in self.docs:
				self.problems.append(f"create: name {doc['name']} was given to two users")
			self.docs[doc["name"]] = (user["user"], doc[self.field])
		return doc

	def save(self, step, user, name, values, allowed=(200,)):
		status, body = self.write(step, user, "PUT", f"{self.base}/{quote(name)}", values)
		if self.expect(step, status, body, allowed) and status == 200:
			with self.lock:
				self.docs[name] = (self.docs[name][0], body["data"][self.field])
			return body["data"]

	def journey(self, n):
		"""What one person does: create, open, edit, save from a stale tab, look at the list."""
		user, scenario = self.users[n], self.scenario
		doc = self.create(user, n)
		if not doc:
			return
		name, path = doc["name"], f"{self.base}/{quote(doc['name'])}"
		status, body = self.client.call("open", user, "GET", path)
		if self.expect("open", status, body):
			for field, value in scenario.get("expect", {}).items():
				if body["data"].get(field) != value:
					self.problem(f"open: {field} is {body['data'].get(field)!r}, expected {value!r}")
		values = fill(scenario["update"], run=self.run, n=n)
		saved = self.save("update", user, name, {**values, "modified": doc["modified"]})
		if saved and any(saved.get(key) != value for key, value in values.items() if not isinstance(value, list)):
			self.problem(f"update: {name} did not keep the new values")
		if saved:
			stale = {self.field: f"{self.run} STALE", "modified": doc["modified"]}
			status, body = self.client.call("stale save", user, "PUT", path, stale)
			if status == 200:
				self.problem(f"stale save: {name} was silently overwritten from an old copy")
			else:
				self.expect("stale save", status, body, (409, 417))
		query = urlencode({"fields": '["name","owner"]', "order_by": "creation desc", "limit_page_length": 20})
		status, body = self.client.call("list", user, "GET", f"{self.base}?{query}")
		if self.expect("list", status, body):
			if scenario.get("private") and any(row["owner"] != user["user"] for row in body["data"]):
				self.problem(f"list: {user['user']} can see documents of other users")
			if scenario.get("private") and name not in {row["name"] for row in body["data"]}:
				self.problem(f"list: {user['user']} cannot find their own {name}")

	def snoop(self, n, names):
		"""User n opens and edits a document that belongs to somebody else."""
		user, name = self.users[n], names[(n + 1) % len(names)]
		if self.docs[name][0] == user["user"]:
			return
		path = f"{self.base}/{quote(name)}"
		for step, method, data in (("foreign open", "GET", None), ("foreign edit", "PUT", {self.field: "HACKED"})):
			status, body = self.client.call(step, user, method, path, data)
			if status == 200:
				self.problem(f"{step}: {user['user']} got into {name}")
			else:
				self.expect(step, status, body, (403, 404))

	def many_tabs(self, tabs=20):
		"""One document is open in many tabs; each adds its mark. No saved mark may disappear."""
		user = self.users[0]
		doc = self.create(user, "tabs")
		if not doc:
			return
		path = f"{self.base}/{quote(doc['name'])}"
		saved = []

		def tab(i):
			mark = chr(ord("a") + i)
			for _try in range(200):
				status, body = self.client.call("tab open", user, "GET", path)
				if not self.expect("tab open", status, body):
					return
				current = body["data"]
				text = current[self.field] + mark
				status, body = self.client.call(
					"tab save", user, "PUT", path, {self.field: text, "modified": current["modified"]}
				)
				if status == 200:
					with self.lock:
						saved.append(mark)
					return
				if not is_busy(status, body) and not self.expect("tab save", status, body, (409, 417)):
					return
			self.problem("tab save: gave up after 200 tries")

		with ThreadPoolExecutor(tabs) as pool:
			list(pool.map(tab, range(tabs)))
		status, body = self.client.call("tab open", user, "GET", path)
		if self.expect("tab open", status, body):
			final = body["data"][self.field]
			with self.lock:
				self.docs[doc["name"]] = (user["user"], final)
			lost = [mark for mark in saved if mark not in final[len(doc[self.field]) :]]
			if lost:
				self.problem(f"lost update: {len(lost)} of {len(saved)} saved edits disappeared")

	def double_click(self, clicks=20):
		"""An action that may happen once is clicked many times at the same moment."""
		user, method = self.users[0], self.scenario["once_method"]
		doc = self.create(user, "click")
		if not doc:
			return
		if self.scenario.get("submit") and not self.save("submit", user, doc["name"], {"docstatus": 1}):
			return
		path = f"/api/v2/document/{quote(self.scenario['doctype'])}/{quote(doc['name'])}/method/{method}"
		barrier = threading.Barrier(clicks)

		def click(_i):
			barrier.wait()
			return self.client.call("double click", user, "POST", path, {})

		with ThreadPoolExecutor(clicks) as pool:
			answers = list(pool.map(click, range(clicks)))
		worked = sum(status == 200 for status, _body in answers)
		if worked != 1:
			self.problem(f"double click: {method} worked {worked} times, expected exactly 1")
		for status, body in answers:
			if status != 200 and not is_busy(status, body):
				self.expect("double click", status, body, (409, 417))


def run(args, scenario):
	with open(args.state) as f:
		state = json.load(f)
	users = state["users"][: args.users]
	if len(users) < args.users:
		sys.exit(f"Only {len(users)} users exist: run setup --users {args.users}")
	client = Client(args.url, state["site"], args.timeout)
	status, body = client.call("warm up", users[0], "GET", "/api/method/frappe.auth.get_logged_user")
	if status != 200 or body.get("message") != users[0]["user"]:
		sys.exit(f"{args.url} does not serve {state['site']}: HTTP {status} {reason(body)}")

	work = Run(client, scenario, users, f"LT{uuid.uuid4().hex[:8]}")
	started, clock = time.time(), time.perf_counter()
	with ThreadPoolExecutor(args.concurrency) as pool:
		list(pool.map(work.journey, range(len(users))))
		if scenario.get("private") and work.docs:
			names = sorted(work.docs)
			list(pool.map(lambda n: work.snoop(n, names), range(len(users))))
	seconds = time.perf_counter() - clock
	work.many_tabs()
	if scenario.get("once_method"):
		work.double_click()

	state["result"] = {"run": work.run, "started": started, "docs": work.docs}
	with open(args.state, "w") as f:
		json.dump(state, f)

	total = sum(map(len, client.times.values()))
	print(f"{len(users)} users, {args.concurrency} at the same moment, {total} requests, {seconds:.1f}s")
	print(f"{'step':<14}{'calls':>7}{'p50 ms':>9}{'p95 ms':>9}{'max ms':>9}  HTTP answers")
	for step, times in client.times.items():
		times.sort()
		p50, p95 = times[len(times) // 2], times[min(len(times) - 1, int(len(times) * 0.95))]
		answers = ", ".join(f"{s}: {n}" for (name, s), n in sorted(client.statuses.items()) if name == step)
		print(f"{step:<14}{len(times):>7}{p50 * 1000:>9.0f}{p95 * 1000:>9.0f}{times[-1] * 1000:>9.0f}  {answers}")
	share = work.busy / max(work.writes, 1)
	print(f"busy: {work.busy} of {work.writes} saves were refused by the database and had to be repeated")
	if share > args.max_busy:
		work.problems.append(f"busy: {share:.1%} of saves were refused, limit is {args.max_busy:.1%}, see SKILL.md")
	finish(work.problems)


def finish(problems):
	if not problems:
		print("PASS: no problems")
		return
	print(f"FAIL: {len(problems)} problems")
	groups = defaultdict(list)
	for text in problems:
		# The same problem on another user or document is one line in the report.
		groups[re.sub(r"\S*\d{3,}\S*", "<..>", text)].append(text)
	for texts in sorted(groups.values(), key=len, reverse=True)[:20]:
		print(f"  {len(texts)} x {texts[0]}")
	sys.exit(1)


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("command", choices=["setup", "run", "verify"])
	parser.add_argument("--scenario", required=True, help="JSON file, see examples/")
	parser.add_argument("--state", required=True, help="private file that keeps the users' keys and the results")
	parser.add_argument("--site", help="setup only")
	parser.add_argument("--url", default="http://127.0.0.1:8000")
	parser.add_argument("--users", type=int, default=1000)
	parser.add_argument("--concurrency", type=int, default=100, help="users working at the same moment")
	parser.add_argument("--max-busy", type=float, default=0.01, help="share of saves that may need a repeat")
	parser.add_argument("--timeout", type=float, default=60)
	args = parser.parse_args()
	if args.command == "setup" and not args.site:
		parser.error("setup needs --site")
	with open(args.scenario) as f:
		scenario = json.load(f)
	{"setup": setup, "run": run, "verify": verify}[args.command](args, scenario)


if __name__ == "__main__":
	main()
