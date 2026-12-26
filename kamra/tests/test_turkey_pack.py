"""Türkiye defaults and the localization seam; no database writes."""

from decimal import Decimal
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import frappe

from kamra import hooks, localization
from kamra.localization import turkey


TCMB_SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<Tarih_Date Tarih="07.12.2026" Date="12/07/2026" Bulten_No="2026/231">
  <Currency CrossOrder="0" Kod="USD" CurrencyCode="USD">
    <Unit>1</Unit><Isim>ABD DOLARI</Isim><CurrencyName>US DOLLAR</CurrencyName>
    <ForexBuying>42.1000</ForexBuying><ForexSelling>42.1800</ForexSelling>
    <BanknoteBuying>42.0700</BanknoteBuying><BanknoteSelling>42.2400</BanknoteSelling>
  </Currency>
  <Currency CrossOrder="1" Kod="JPY" CurrencyCode="JPY">
    <Unit>100</Unit><Isim>JAPON YENİ</Isim><CurrencyName>JAPENESE YEN</CurrencyName>
    <ForexBuying>27.5000</ForexBuying><ForexSelling>27.7000</ForexSelling>
    <BanknoteBuying>27.4000</BanknoteBuying><BanknoteSelling>27.9000</BanknoteSelling>
  </Currency>
  <Currency CrossOrder="2" Kod="XDR" CurrencyCode="XDR">
    <Unit>1</Unit><Isim>ÖZEL ÇEKME HAKKI (SDR)</Isim><CurrencyName>SPECIAL DRAWING RIGHT (SDR)</CurrencyName>
    <ForexBuying>57.0000</ForexBuying><ForexSelling></ForexSelling>
    <BanknoteBuying></BanknoteBuying><BanknoteSelling></BanknoteSelling>
  </Currency>
</Tarih_Date>
""".encode()


def _raise(msg, *a, **k):
	raise frappe.ValidationError(msg)


class TestTurkeyPack(unittest.TestCase):
	def test_regional_defaults(self):
		self.assertEqual(turkey.DEFAULT_CURRENCY, "TRY")
		self.assertEqual(ZoneInfo(turkey.DEFAULT_TIMEZONE).key, "Europe/Istanbul")
		self.assertEqual(turkey.DEFAULT_NATIONALITY, "Turkish")
		self.assertEqual(turkey.HOME_COUNTRY_ISO3, "TUR")
		self.assertEqual(localization.payment_modes(turkey), ["Cash", "Card", "Bank Transfer"])
		self.assertIn("T.C. Kimlik Kartı", localization.id_types(turkey))
		# older records typed "Passport" keep validating
		self.assertIn("Passport", localization.id_types(turkey))
		self.assertNotIn("Aadhaar", localization.id_types(turkey))
		self.assertEqual(turkey.ROOM_LEVY_LABEL, "Konaklama Vergisi")
		self.assertEqual(turkey.NOTICE_LANGUAGES, ["tr", "en"])
		self.assertEqual(localization.invoice_title(turkey), "Fatura")
		self.assertIn("KVKK", localization.privacy_terms(turkey)["privacy_authority"])

	def test_turkish_guests_are_home_nationals(self):
		self.assertFalse(localization.is_foreign_national(turkey, "Turkish"))
		self.assertFalse(localization.is_foreign_national(turkey, "TUR"))
		self.assertTrue(localization.is_foreign_national(turkey, "German"))

	def test_children_keep_their_id(self):
		self.assertTrue(localization.minor_id_kept(turkey, "Turkish"))

	def test_room_rate_defaults_to_ten(self):
		for doc in (None, {}, {"tax_percent": None}, {"tax_percent": ""}):
			with self.subTest(doc=doc):
				self.assertEqual(turkey.calculate_room_tax("P", doc, 2500), Decimal("10"))

	def test_explicit_room_percent_is_preserved(self):
		for value in (10, 20, "1.00", Decimal("20")):
			self.assertEqual(turkey.calculate_room_tax("P", {"tax_percent": value}, 100),
			                 Decimal(str(value)))

	def test_fnb_services_and_options(self):
		self.assertEqual(turkey.fnb_tax_rate("P"), 10.0)
		self.assertEqual(turkey.services_tax_rate("P"), 20.0)
		self.assertEqual(localization.services_tax_rate(turkey, "P"), 20.0)
		self.assertEqual(turkey.tax_rate_options("P"), [0, 1, 10, 20])

	def test_invoice_context(self):
		ctx = turkey.invoice_context(frappe._dict(name=None))
		self.assertEqual(ctx["tax_label"], "KDV")
		self.assertEqual(ctx["tax_id_label"], "VKN/TCKN")
		self.assertEqual(ctx["split"], [("kdv", Decimal("1"))])
		self.assertIn("Konaklama vergisi", ctx["footer"])
		self.assertEqual(turkey.invoice_context({"city": "Lüleburgaz"})["place_of_supply"],
		                 "Lüleburgaz")

	def test_locale(self):
		loc = turkey.locale({"currency": None})
		self.assertEqual((loc["currency"], loc["currency_symbol"], loc["locale"]),
		                 ("TRY", "₺", "tr-TR"))
		self.assertEqual(loc["tax_label"], "KDV")
		self.assertEqual(loc["tax_rates"], [0, 1, 10, 20])
		self.assertEqual(turkey.locale({"currency": "EUR"})["currency"], "EUR")

	def test_number_words(self):
		cases = {
			0: "sıfır", 1: "bir", 10: "on", 11: "on bir", 100: "yüz", 101: "yüz bir",
			200: "iki yüz", 1000: "bin", 1001: "bin bir", 2000: "iki bin",
			11000: "on bir bin", 100000: "yüz bin", 1234: "bin iki yüz otuz dört",
			1000000: "bir milyon", 2001000: "iki milyon bin",
			1000000000: "bir milyar",
			# only a group of exactly one drops "bir": 101.001, 111.001 and a
			# small million after a milyar are where num2words 0.5.14 goes wrong
			101001: "yüz bir bin bir", 111001: "yüz on bir bin bir",
			82008223918: "seksen iki milyar sekiz milyon iki yüz yirmi üç bin dokuz yüz on sekiz",
		}
		for n, words in cases.items():
			with self.subTest(n=n):
				self.assertEqual(turkey.number_words(n), words)

	def test_amount_in_words(self):
		lira = {"currency": "TRY"}
		self.assertEqual(turkey.amount_in_words(lira, 1234.56),
		                 "Yalnız bin iki yüz otuz dört Türk Lirası elli altı Kuruş")
		self.assertEqual(turkey.amount_in_words(lira, 100), "Yalnız yüz Türk Lirası")
		self.assertEqual(turkey.amount_in_words(lira, 0.05), "Yalnız sıfır Türk Lirası beş Kuruş")
		self.assertEqual(turkey.amount_in_words(lira, "10.005"),
		                 "Yalnız on Türk Lirası bir Kuruş")
		self.assertEqual(turkey.amount_in_words({"currency": "EUR"}, 12.5),
		                 "Yalnız on iki EUR 50/100")
		# the seam's accessor reaches the pack's own wording
		self.assertTrue(localization.amount_in_words(turkey, lira, 5).startswith("Yalnız beş"))

	def test_parse_tcmb(self):
		rates, as_of = turkey.parse_tcmb(TCMB_SAMPLE, "ForexBuying")
		self.assertEqual(as_of, "07.12.2026")
		self.assertAlmostEqual(rates["USD"], 42.10)
		self.assertAlmostEqual(rates["JPY"], 0.275)  # quoted per 100 yen
		self.assertAlmostEqual(rates["XDR"], 57.0)
		banknote, _ = turkey.parse_tcmb(TCMB_SAMPLE, "BanknoteBuying")
		self.assertAlmostEqual(banknote["USD"], 42.07)
		self.assertNotIn("XDR", banknote)  # blank rate skipped

	def test_tcmb_rate_field_setting(self):
		with patch.object(turkey.frappe, "conf", frappe._dict()):
			self.assertEqual(turkey.tcmb_rate_field(), "ForexBuying")
		with patch.object(turkey.frappe, "conf", frappe._dict(kamra_tcmb_rate_field="BanknoteBuying")):
			self.assertEqual(turkey.tcmb_rate_field(), "BanknoteBuying")
		with patch.object(turkey.frappe, "conf", frappe._dict(kamra_tcmb_rate_field="Mid")), \
				patch.object(turkey.frappe, "throw", _raise):
			with self.assertRaises(frappe.ValidationError):
				turkey.tcmb_rate_field()

	def test_market_rates_refuses_other_home(self):
		with patch.object(turkey.frappe, "throw", _raise), \
				patch.object(turkey, "tcmb_rate_field", return_value="ForexBuying"):
			with self.assertRaises(frappe.ValidationError) as caught:
				turkey.market_rates("EUR")
		self.assertIn("TCMB quotes rates in TRY", str(caught.exception))

	def test_hook_resolves_both_names(self):
		self.assertEqual(hooks.kamra_localization["Türkiye"], "kamra.localization.turkey")
		self.assertEqual(hooks.kamra_localization["Turkey"], "kamra.localization.turkey")
		mapping = {key: [value] for key, value in hooks.kamra_localization.items()}
		with patch.object(localization.frappe, "get_hooks", return_value=mapping):
			self.assertIs(localization.pack_for_country("Türkiye"), turkey)
			self.assertIs(localization.pack_for_country("Turkey"), turkey)
			countries = {row["country"]: row for row in localization.supported_countries()}
			self.assertEqual(countries["Türkiye"]["currency"], "TRY")
			self.assertEqual(countries["Türkiye"]["timezone"], "Europe/Istanbul")

	def test_no_einvoice_or_gateways_yet(self):
		self.assertEqual(localization.payment_gateways(turkey), [])
		self.assertFalse(hasattr(turkey, "on_invoice_issued"))
		self.assertFalse(hasattr(turkey, "tax_return_rows"))
