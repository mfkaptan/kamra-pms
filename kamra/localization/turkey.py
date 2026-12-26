"""Türkiye country pack.

Glossary (Turkish terms used in this pack, its tests and the desk):
  KDV (katma değer vergisi)  value added tax. Rates 1%, 10% and 20%.
  konaklama vergisi          accommodation tax: a % of the room price,
                             charged on top of it and outside the KDV base
  TL / ₺ / TRY               Türk lirası, the Turkish lira. 1 lira = 100 kuruş
  kuruş                      the lira's hundredth
  "Yalnız …"                 "only …": how a Turkish invoice spells out its
                             total in words, e.g. "Yalnız yüz Türk Lirası"
  fatura                     invoice
  VKN                        vergi kimlik numarası: a company's 10-digit tax number
  TCKN                       T.C. kimlik numarası: a citizen's 11-digit ID number,
                             which doubles as a person's tax number
  T.C. Kimlik Kartı          the Turkish national ID card
  TCMB                       Türkiye Cumhuriyet Merkez Bankası, the central
                             bank, which publishes the official daily rates
  döviz alış / efektif alış  the bank buys foreign currency as a transfer
                             (ForexBuying) or as cash (BanknoteBuying)
  KVKK                       Kişisel Verilerin Korunması Kanunu, the data
                             protection law (No. 6698), and the authority
                             (Kurum) that enforces it
  KBS                        Kimlik Bildirim Sistemi: the police / jandarma
                             register hotels report their guests to
  GİB                        Gelir İdaresi Başkanlığı, the revenue administration
  e-Fatura / e-Arşiv         GİB's electronic invoices: business buyers /
                             everyone else

Tax rates the pack applies:
  - room nights: the Room Type's tax percent, 10% when unset
  - restaurant food and soft drinks: 10%
  - laundry, spa, hall hire, wedding organisation and other services: 20%
  - alcohol: 20%. Mark the charge as alcohol and pick 20

Konaklama vergisi (Law No. 7194). As with every Kamra pack, this one
supplies only the levy's label. The operator sets the levy under Settings:
percent of room rate, "levy is taxed" off, "levy applies to room only" on.
The rate has changed more than once since 2023, so it is an operator
setting. Confirm it with the property's accountant.

Exchange rates come from the TCMB daily bulletin. Which column a hotel
books foreign money at is an accounting choice, so it is a site setting:
`bench --site <site> set-config kamra_tcmb_rate_field BanknoteBuying`
(default ForexBuying).

Not in this pack yet. A follow-up can add them through the existing hooks
without changing the seam:
  - e-Fatura / e-Arşiv through a GİB integrator (on_invoice_issued and
    the other invoice hooks are deliberately left out)
  - KBS guest reporting
  - the monthly konaklama vergisi return and the Ministry of Culture and
    Tourism occupancy statistics

Sources (checked 2026-12-07):
- KDV Kanunu No. 3065, art. 28; Cumhurbaşkanı Kararı No. 7346 (RG 07.07.2023)
- Law No. 7194, art. 1-8 (konaklama vergisi)
- TCMB daily rates: https://www.tcmb.gov.tr/kurlar/today.xml
"""

import math
from decimal import ROUND_HALF_UP, Decimal
from xml.etree import ElementTree

import frappe
import requests

DEFAULT_VAT = Decimal("10")       # room nights
FNB_VAT = Decimal("10")           # restaurant food and soft drinks
STANDARD_VAT = Decimal("20")      # services, hall hire, weddings, alcohol

DEFAULT_CURRENCY = "TRY"
# foreign money guests bring most; Settings, Finance, Exchange rates can change it
FX_CURRENCIES = ["EUR", "USD", "GBP"]
DEFAULT_TIMEZONE = "Europe/Istanbul"
DEFAULT_NATIONALITY = "Turkish"
# KBS records everyone given a room, so a child keeps the ID number too
MINOR_IDS = "all"
# a passport or ID card MRZ names the country by this code
HOME_COUNTRY_ISO3 = "TUR"
# named in the guest privacy notice
PRIVACY_AUTHORITY = "Kişisel Verileri Koruma Kurumu (KVKK)"
# the official guest register a Turkish hotel reports to
GUEST_REPORT = "KBS (Kimlik Bildirim Sistemi)"
ID_TYPES = ["T.C. Kimlik Kartı", "Passport", "Residence Permit", "Driving License", "Other"]
PAYMENT_MODES = ["Cash", "Card", "Bank Transfer"]
# notes and coins the till counts at close, largest first
CASH_DENOMINATIONS = (200, 100, 50, 20, 10, 5, 1, 0.5, 0.25, 0.1, 0.05, 0.01)
ROOM_LEVY_LABEL = "Konaklama Vergisi"
NOTICE_LANGUAGES = ["tr", "en"]
INVOICE_TITLE = "Fatura"


def calculate_room_tax(property, room_type_doc, nightly_rate) -> Decimal:
	"""KDV on lodging - unset means 10%."""
	v = room_type_doc.get("tax_percent") if room_type_doc else None
	return Decimal(str(v)) if v else DEFAULT_VAT


def fnb_tax_rate(property) -> float:
	"""Restaurant food and soft drinks: 10%. Alcohol is 20% and must be
	posted as alcohol."""
	return float(FNB_VAT)


def services_tax_rate(property) -> float:
	"""Laundry, spa, hall hire, wedding organisation: 20%."""
	return float(STANDARD_VAT)


def tax_rate_options(property) -> list:
	return [0, 1, 10, 20]


def invoice_context(prop_doc) -> dict:
	return {
		"tax_label": "KDV",
		"tax_id_label": "VKN/TCKN",
		"service_code": None,
		"sac": None,
		"place_of_supply": prop_doc.get("city") or prop_doc.get("state"),
		# one national VAT; the 10% and 20% lines keep their own rates
		"split": [("kdv", Decimal("1"))],
		"footer": "Konaklama vergisi KDV matrahına dahil değildir ve ayrı "
		          "satırda gösterilir. / The accommodation tax is outside "
		          "the KDV base and shown on its own line.",
	}


def locale(prop_doc) -> dict:
	return {
		"currency_symbol": "₺",
		"locale": "tr-TR",
		"currency": prop_doc.get("currency") or DEFAULT_CURRENCY,
		"tax_label": "KDV",
		"tax_id_label": "VKN/TCKN",
		"tax_rates": tax_rate_options(prop_doc.get("name")),
	}


# ── amount in words ──────────────────────────────────────────────────────
_ONES = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
_TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]
_SCALES = ["", "bin", "milyon", "milyar", "trilyon"]


def _hundreds(n: int) -> list[str]:
	h, rest = divmod(n, 100)
	t, o = divmod(rest, 10)
	out = []
	if h:
		# "yüz", never "bir yüz"
		out += ([_ONES[h]] if h > 1 else []) + ["yüz"]
	if t:
		out.append(_TENS[t])
	if o:
		out.append(_ONES[o])
	return out


def number_words(n: int) -> str:
	"""Turkish cardinal words for a whole number: 1234 -> "bin iki yüz otuz dört"."""
	if n == 0:
		return "sıfır"
	if n < 0:
		return "eksi " + number_words(-n)
	groups = []
	while n:
		n, g = divmod(n, 1000)
		groups.append(g)
	if len(groups) > len(_SCALES):
		raise ValueError("amount too large to spell")
	words = []
	for i in range(len(groups) - 1, -1, -1):
		g = groups[i]
		if not g:
			continue
		if i == 1 and g == 1:
			# exactly one thousand is "bin", never "bir bin"
			words.append("bin")
			continue
		words += _hundreds(g)
		if _SCALES[i]:
			words.append(_SCALES[i])
	return " ".join(words)


def amount_in_words(prop_doc, amount) -> str:
	""""Yalnız bin iki yüz otuz dört Türk Lirası elli altı Kuruş" - the
	wording Turkish invoices print under the total. Another billing
	currency keeps its ISO code in place of lira and kuruş."""
	value = Decimal(str(amount or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
	sign = "eksi " if value < 0 else ""
	value = abs(value)
	whole = int(value)
	cents = int((value - whole) * 100)
	currency = (prop_doc.get("currency") if prop_doc else None) or DEFAULT_CURRENCY
	if currency == "TRY":
		major, minor = "Türk Lirası", "Kuruş"
	else:
		major, minor = currency, "/100"
	text = f"Yalnız {sign}{number_words(whole)} {major}"
	if cents:
		text += f" {number_words(cents)} {minor}" if currency == "TRY" else f" {cents:02d}{minor}"
	return text


# ── official exchange rates (TCMB) ───────────────────────────────────────
TCMB_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
TCMB_TIMEOUT_S = 5
TCMB_MAX_BYTES = 256 * 1024  # the real bulletin is ~15 KB
TCMB_RATE_FIELDS = ("ForexBuying", "ForexSelling", "BanknoteBuying", "BanknoteSelling")


def tcmb_rate_field() -> str:
	"""Which bulletin column to book at. An accounting choice, so a site
	setting (kamra_tcmb_rate_field); ForexBuying unless set."""
	field = (frappe.conf.get("kamra_tcmb_rate_field") or "ForexBuying").strip()
	if field not in TCMB_RATE_FIELDS:
		frappe.throw(f"kamra_tcmb_rate_field must be one of {', '.join(TCMB_RATE_FIELDS)}, "
		             f"not {field!r}.")
	return field


def parse_tcmb(body: bytes, field: str) -> tuple[dict, str | None]:
	"""{ISO code: lira per 1 unit} and the bulletin date from TCMB's
	today.xml. The bulletin quotes some currencies per 100 units (JPY):
	the <Unit> element divides that out. A blank or non-numeric rate is
	skipped (XDR has no banknote rate)."""
	root = ElementTree.fromstring(body)
	rates = {}
	for cur in root.iter("Currency"):
		code = (cur.get("CurrencyCode") or cur.get("Kod") or "").strip().upper()
		if not (len(code) == 3 and code.isalpha()):
			continue
		try:
			unit = float((cur.findtext("Unit") or "1").strip() or 1)
			value = float((cur.findtext(field) or "").strip()) / unit
		except (TypeError, ValueError, ZeroDivisionError):
			continue
		if math.isfinite(value) and value > 0:
			rates[code] = value
	# Date="12/05/2026" is MM/DD/YYYY; Tarih="05.12.2026" is DD.MM.YYYY
	as_of = root.get("Tarih") or root.get("Date")
	return rates, as_of


def market_rates(home: str) -> tuple[dict, str | None]:
	"""Today's TCMB rates, lira per 1 foreign unit. The reply is untrusted:
	size-capped, no redirects, and only finite positive numbers kept."""
	try:
		if (home or "").upper() != "TRY":
			raise ValueError(f"TCMB quotes rates in TRY, not {home}")
		field = tcmb_rate_field()
		r = requests.get(TCMB_URL, timeout=TCMB_TIMEOUT_S, stream=True, allow_redirects=False)
		r.raise_for_status()
		body = r.raw.read(TCMB_MAX_BYTES + 1, decode_content=True)
		if len(body) > TCMB_MAX_BYTES:
			raise ValueError("reply too large")
		rates, as_of = parse_tcmb(body, field)
		if not rates:
			raise ValueError("no rates in the bulletin")
	except Exception as e:
		frappe.throw(f"Could not fetch TCMB exchange rates ({type(e).__name__}: {e}). "
		             "Today's rates are unchanged; type them in on the Currency Desk.")
	return rates, as_of
