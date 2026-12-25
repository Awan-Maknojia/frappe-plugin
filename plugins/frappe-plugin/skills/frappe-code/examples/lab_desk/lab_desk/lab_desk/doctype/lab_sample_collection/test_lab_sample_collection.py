# Copyright (c) 2026, Example and Contributors
# See license.txt

import frappe

from lab_desk.lab_desk.doctype.lab_request.lab_request import OverCollectionError, make_sample_collection
from lab_desk.lab_desk.doctype.lab_request.test_lab_request import (
	MANAGER,
	USER,
	IntegrationTestCase,
	make_request,
	make_user,
)


class TestLabSampleCollection(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_user(USER, "Lab User")
		make_user(MANAGER, "Lab Manager")

	def setUp(self):
		super().setUp()
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(USER)
		self.request = make_request(items=[{"item_name": "A", "qty": 3}, {"item_name": "B", "qty": 1}])
		self.request.submit()
		frappe.set_user(MANAGER)

	def assert_collected(self, status, percent):
		self.request.reload()
		self.assertEqual(self.request.collection_status, status)
		self.assertEqual(self.request.per_collected, percent)

	def test_partly_then_fully_collected(self):
		first = make_sample_collection(self.request.name)
		self.assertEqual([row.qty for row in first.items], [3, 1])
		first.items[0].qty = 1
		first.insert()
		self.assert_collected("Not Collected", 0)
		first.submit()
		self.assert_collected("Partly Collected", 50)

		second = make_sample_collection(self.request.name)
		self.assertEqual([(row.item_name, row.qty) for row in second.items], [("A", 2)])
		second.insert().submit()
		self.assert_collected("Fully Collected", 100)
		self.assertRaises(frappe.ValidationError, make_sample_collection, self.request.name)

	def test_cancel_gives_quantity_back(self):
		collection = make_sample_collection(self.request.name).insert()
		collection.submit()
		collection.cancel()
		self.assert_collected("Not Collected", 0)
		self.assertEqual([row.collected_qty for row in self.request.items], [0, 0])

	def test_cannot_collect_more_than_requested(self):
		first, second = (make_sample_collection(self.request.name).insert() for _i in range(2))
		first.submit()
		self.assertRaises(OverCollectionError, second.submit)

	def test_draft_request_cannot_be_collected(self):
		draft = make_request()
		self.assertRaises(frappe.ValidationError, make_sample_collection, draft.name)

	def test_row_of_another_request_is_rejected(self):
		collection = make_sample_collection(self.request.name)
		collection.items[0].lab_request_item = make_request().items[0].name
		self.assertRaises(frappe.ValidationError, collection.insert)

	def test_request_with_collection_cannot_be_cancelled(self):
		make_sample_collection(self.request.name).insert().submit()
		self.request.reload()
		self.assertRaises(frappe.LinkExistsError, self.request.cancel)

	def test_lab_user_cannot_collect(self):
		frappe.set_user(USER)
		self.assertRaises(frappe.PermissionError, make_sample_collection, self.request.name)
