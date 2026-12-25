# Copyright (c) 2026, Example and Contributors
# See license.txt

import frappe
from frappe.utils import nowdate

try:
	from frappe.tests import IntegrationTestCase
except ImportError:  # v15
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

USER = "lab.user@example.com"
OTHER_USER = "lab.other@example.com"
MANAGER = "lab.manager@example.com"
NO_ROLE = "lab.norole@example.com"


class TestLabRequest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_user(USER, "Lab User")
		make_user(OTHER_USER, "Lab User")
		make_user(MANAGER, "Lab Manager")
		make_user(NO_ROLE)

	def setUp(self):
		super().setUp()
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(USER)

	def test_totals_ignore_client_values(self):
		request = make_request(items=[{"item_name": "A", "qty": 3, "rate": 10.5, "amount": 1}], total=1)
		self.assertEqual(request.items[0].amount, 31.5)
		self.assertEqual(request.total, 31.5)

	def test_invalid_rows_are_rejected(self):
		for row in ({"qty": 0, "rate": 1}, {"qty": -1, "rate": 1}, {"qty": 1, "rate": -1}):
			with self.subTest(row=row):
				self.assertRaises(frappe.ValidationError, make_request, items=[{"item_name": "A", **row}])
		self.assertRaises(frappe.MandatoryError, make_request, items=[])

	def test_status_follows_docstatus(self):
		request = make_request()
		self.assertEqual(request.status, "Draft")
		request.submit()
		self.assertEqual(request.db_get("status"), "Submitted")
		frappe.set_user(MANAGER)
		request = frappe.get_doc("Lab Request", request.name)
		request.cancel()
		self.assertEqual(request.db_get("status"), "Cancelled")

	def test_mark_completed_only_once(self):
		request = make_request()
		self.assertRaises(frappe.ValidationError, request.mark_completed)
		request.submit()
		request.mark_completed()
		self.assertEqual(request.db_get("status"), "Completed")
		self.assertRaises(frappe.ValidationError, request.mark_completed)

	def test_user_sees_only_own_requests(self):
		request = make_request()
		frappe.set_user(OTHER_USER)
		self.assertNotIn(request.name, frappe.get_list("Lab Request", pluck="name", limit=0))
		self.assertFalse(frappe.has_permission("Lab Request", "read", request.name))
		other = frappe.get_doc("Lab Request", request.name)
		other.title = "Hijacked"
		self.assertRaises(frappe.PermissionError, other.save)
		frappe.set_user(MANAGER)
		self.assertIn(request.name, frappe.get_list("Lab Request", pluck="name", limit=0))

	def test_user_without_role_is_refused(self):
		frappe.set_user(NO_ROLE)
		self.assertRaises(frappe.PermissionError, make_request)

	def test_stale_form_cannot_overwrite(self):
		request = make_request()
		first, second = (frappe.get_doc("Lab Request", request.name) for _i in range(2))
		first.title = "First"
		first.save()
		second.title = "Second"
		self.assertRaises(frappe.TimestampMismatchError, second.save)

	def test_summary_report(self):
		from lab_desk.lab_desk.report.lab_request_summary.lab_request_summary import execute

		frappe.db.delete("Lab Request")
		make_request()
		make_request().submit()
		_columns, data = execute({"from_date": nowdate(), "to_date": nowdate()})
		self.assertEqual({row.status: row.requests for row in data}, {"Draft": 1, "Submitted": 1})


def make_user(email, *roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	if roles:
		user.add_roles(*roles)
	return user


def make_request(**kwargs):
	return frappe.get_doc(
		{
			"doctype": "Lab Request",
			"title": "Test Request",
			"items": [{"item_name": "A", "qty": 2, "rate": 5}],
			**kwargs,
		}
	).insert()
