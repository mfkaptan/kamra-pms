"""A companion's date of birth: kept, fills the age, follows the child rules."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_years, nowdate

from kamra.api import age_on, create_booking, update_occupants


class OccupantDateOfBirthTestCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")  # nosemgrep: frappe-setuser -- test fixture
		frappe.local.lang = "en"
		# India: a child of the home country keeps name and age only
		prop = frappe.get_doc({"doctype": "Property",
			"property_name": "TEST DOB " + frappe.generate_hash(length=8),
			"country": "India", "currency": "INR"}).insert(ignore_permissions=True).name
		room_type = frappe.get_doc({"doctype": "Room Type", "property": prop,
			"room_type_code": "STD", "room_type_name": "Standard", "base_price": 1000,
			"adults_capacity": 3}).insert(ignore_permissions=True).name
		frappe.get_doc({"doctype": "Room", "property": prop, "room_type": room_type,
			"room_number": "101"}).insert(ignore_permissions=True)
		self.name = create_booking(prop, room_type, str(add_days(nowdate(), 10)),
			str(add_days(nowdate(), 12)), "Main Guest", phone="+91 98000 00001")["reservation"]

	def tearDown(self):
		frappe.db.rollback()

	def save(self, **occupant):
		return update_occupants(self.name, [{"full_name": "Second Guest", **occupant}])["rows"][0]

	def born(self, years):
		return str(add_years(nowdate(), -years))

	def test_completed_years(self):
		self.assertEqual(age_on("2000-03-10", "2026-03-09"), 25)
		self.assertEqual(age_on("2000-03-10", "2026-03-10"), 26)

	def test_kept_and_fills_the_age(self):
		row = self.save(date_of_birth=self.born(30))
		self.assertEqual(row["date_of_birth"], self.born(30))
		self.assertEqual(row["age"], 30)

	def test_left_out_is_kept_and_empty_clears_it(self):
		row = self.save(date_of_birth=self.born(30))
		kept = self.save(row=row["row"])
		self.assertEqual(kept["date_of_birth"], self.born(30))
		cleared = self.save(row=kept["row"], date_of_birth="")
		self.assertIsNone(cleared["date_of_birth"])

	def test_a_home_child_keeps_the_age_only(self):
		for years in (7, 0):
			row = self.save(date_of_birth=self.born(years), nationality="Indian")
			self.assertIsNone(row["date_of_birth"])
			self.assertEqual(row["age"] or 0, years)

	def test_a_foreign_child_keeps_it(self):
		row = self.save(date_of_birth=self.born(7), nationality="German")
		self.assertEqual(row["date_of_birth"], self.born(7))

	def test_not_in_the_future(self):
		with self.assertRaises(frappe.ValidationError):
			self.save(date_of_birth=str(add_days(nowdate(), 1)))
