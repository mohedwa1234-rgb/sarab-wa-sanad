"""Signal-based client prospecting for سراب وسند (original build).

Mohammed's order (2026-12-24): build Sarab's own version of the
lead-finding idea — free brains, no Sellbird code (AGPL), no new
subscription. This module is an original implementation of the
idea only: discover companies, prove a need signal from their own
public website, score (راصد), draft (صائغ), judge (ميزان).

Hard rules, enforced in code and tests:
- DRAFTS ONLY. There is no sender in this module. Every draft is
  sent=False and needs explicit approval before any future send.
- No invented or pattern-guessed emails. Only a general mailbox
  (info@, sales@, ...) published on the company's own website,
  recorded with its source URL.
- No signal without evidence (URL + short snippet from that page).
- No open/click tracking, no automatic follow-up, ever.
- Future send limits: <=5/week, <=2/day, second mailbox only,
  approval before each batch, instant stop on bounce/complaint/
  refusal. Written here, tested, but NOT activated.
- Groq/Gemini are optional advisors only (quota-guarded in
  brain.py); deterministic rules decide and work with no keys.
"""
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.robotparser import RobotFileParser

from . import knowledge as K
from . import quality as Q

ROOT = Path(__file__).resolve().parent.parent
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "SarabWaSanad/1.0 prospecting-dry-run (public pages only)"

MAX_CHECKED = 20
MAX_TARGETED = 10
MAX_PAGES_PER_SITE = 4
PAGE_LIMIT_BYTES = 400_000
FETCH_TIMEOUT = 10

# Future send policy: written and tested, never activated here.
SEND_POLICY = {
    "max_per_week": 5,
    "max_per_day": 2,
    "sender": "second_mailbox_only",
    "approval_before_each_batch": True,
    "stop_on": ("bounce", "complaint", "refusal", "opt_out"),
    "auto_follow_up": False,
    "tracking": False,
    "live_sender": False,
}

GENERAL_MAILBOXES = frozenset({
    "info", "contact", "sales", "hello", "office", "admin",
    "support", "marketing", "export", "orders", "enquiry",
    "enquiries", "mail", "general", "hr", "jobs",
})
EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BANNED_CLAIMS = (
    "نضمن", "ضمان النتيجة", "guarantee", "guaranteed",
    "24/7", "اليوم فقط", "عرض ينتهي اليوم", "آخر فرصة",
    "منع كل الهجمات", "حماية كاملة 100",
)

# Signal rules: (kind, score, offer, keywords). A signal exists
# only when a keyword is found on a fetched public page; the
# snippet around it is the evidence. Absence signals are scored
# low and state exactly which pages were checked.
SIGNAL_RULES = (
    ("hiring_tech", 30, "protection",
     ("مطور برمجيات", "software developer", "مهندس برمجيات",
      "software engineer", "أخصائي تقنية معلومات",
      "it specialist", "مهندس أمن معلومات",
      "information security engineer", "مطور ويب",
      "web developer", "مهندس شبكات", "network engineer")),
    ("expansion", 25, "security",
     ("فرع جديد", "افتتاح فرع", "new branch", "opening soon",
      "قريباً الافتتاح", "خط إنتاج جديد", "new production line",
      "افتتاح مصنع", "new factory opening")),
    ("export", 20, "security",
     ("تصدير إلى", "نصدّر", "exports to", "export products",
      "international markets", "أسواق عالمية",
      "وكلاء في", "distributors in")),
    ("online_sales_gap", 15, "website",
     ()),  # absence signal, handled separately
    ("old_site", 15, "website",
     ()),  # copyright-year / viewport evidence, handled separately
    ("insecure_http", 20, "security",
     ()),  # scheme evidence, handled separately
)
ORDER_KEYWORDS = ("اطلب", "طلب أونلاين", "احجز", "حجز", "order online",
                  "book now", "add to cart", "سلة", "متجر", "shop now")
# Offer-fit (Mohammed, 2026-12-24: ADHAM draft had no convincing
# reason). A software/tech/web company never gets a website
# offer — it builds sites itself. And "no online order/booking"
# is a need only for a business that actually sells/books to the
# public (shop, clinic, restaurant, hotel...), proven from its
# own pages; for B2B/enterprise firms it convinces nobody.
TECH_KEYWORDS = (
    "software", "برمجيات", "technology solutions", "حلول تقنية",
    "custom software", "web development", "تطوير مواقع",
    "managed hosting", "استضافة", "information technology",
    "تقنية المعلومات", "software development", "تطوير برمجيات",
    "enterprise software", "it solutions", "حلول برمجية")
PUBLIC_SALES_KEYWORDS = (
    "مطعم", "restaurant", "عيادة", "clinic", "فندق", "hotel",
    "منتجاتنا", "our products", "قائمة طعام", "menu",
    "غرف", "rooms", "مواعيد", "appointments", "حلويات",
    "مخبز", "bakery", "صيدلية", "pharmacy", "بوتيك",
    "boutique", "أزياء", "fashion store", "retail")


def company_profile(company, pages):
    """Nature of the business from its own public pages + name/
    sector: is_tech (never a website offer) and public_sales
    (sells/books to the public, with evidence)."""
    text = " ".join(p["text"] for p in pages)
    haystack = " ".join([company.get("name", ""),
                         str(company.get("sector", "")), text]).lower()
    tech_hit = next((k for k in TECH_KEYWORDS if k in haystack), None)
    sales_hit = next((k for k in PUBLIC_SALES_KEYWORDS
                      if k in haystack), None)
    return {"is_tech": bool(tech_hit), "tech_evidence": tech_hit,
            "public_sales": bool(sales_hit),
            "public_sales_evidence": sales_hit}
OFFERS_TEXT = {
    "security": (
        "اشتراك الأمن السيبراني الدفاعي",
        K.OFFERS["security_monthly_launch_usdc"],
        K.OFFERS["security_monthly_official_usdc"], "USDC شهرياً"),
    "protection": (
        "اشتراك حماية الكود",
        K.OFFERS["protection_monthly_launch_usdc"],
        K.OFFERS["protection_monthly_official_usdc"], "USDC شهرياً"),
    "website": (
        "موقع شركة احترافي", K.OFFERS["website_offer_usd"],
        K.OFFERS["website_offer_usd"], "USD"),
}


# ---------- discovery: OpenStreetMap / Overpass (free) ----------
def overpass_query(bbox, sector="manufacturing", limit=60):
    """bbox = (south, west, north, east). One sector, one city."""
    s, w, n, e = bbox
    area = f"({s},{w},{n},{e})"
    if sector == "manufacturing":
        selectors = (f'nwr["man_made"="works"]{area};'
                     f'nwr["industrial"]{area};'
                     f'nwr["craft"]{area};')
    elif sector == "all":
        selectors = (f'nwr["office"]{area};nwr["shop"]{area};'
                     f'nwr["craft"]{area};nwr["industrial"]{area};'
                     f'nwr["man_made"="works"]{area};'
                     f'nwr["amenity"~"restaurant|cafe|clinic|hotel"]'
                     f'{area};')
    else:
        selectors = (f'nwr["office"="company"]{area};'
                     f'nwr["shop"]{area};')
    return (f"[out:json][timeout:25];({selectors});"
            f"out center tags {int(limit)};")


def _default_transport(url, data=None, timeout=FETCH_TIMEOUT,
                       limit=PAGE_LIMIT_BYTES):
    req = urllib.request.Request(
        url, data=data,
        headers={"User-Agent": USER_AGENT,
                 "Accept-Encoding": "identity"})
    # Environment proxy only (VM egress / GitHub Actions direct).
    # Public pages and Overpass only; no credentials ever sent.
    opener = urllib.request.build_opener()
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read(limit + 1)
        final_url = resp.geturl()
    if len(raw) > limit:
        raise ValueError("response too large")
    return raw, final_url


def parse_osm(payload):
    """OSM elements -> companies with a name and a public website.
    OSM email tags are ignored on purpose: an address counts only
    when published on the company's own website (checked later)."""
    companies, seen = [], set()
    for el in (payload or {}).get("elements", []):
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        website = (tags.get("website") or
                   tags.get("contact:website") or "").strip()
        if not name or not website.startswith(("http://", "https://")):
            continue
        host = urllib.parse.urlsplit(website).hostname or ""
        key = host.lower().removeprefix("www.")
        if not host or key in seen:
            continue
        seen.add(key)
        companies.append({
            "name": name, "website": website, "host": key,
            "sector": tags.get("industrial") or tags.get("craft")
            or tags.get("man_made") or "company",
            "source": "openstreetmap",
            "osm_id": f"{el.get('type')}/{el.get('id')}",
        })
    return companies


SOCIAL_HOSTS = frozenset({"facebook.com", "m.facebook.com",
                          "instagram.com", "business.site"})
SKIP_AMENITIES = frozenset({"school", "hospital", "university",
                            "government", "atm", "dentist"})


def parse_osm_map(raw):
    """OSM map-API XML fallback (Overpass unreachable from some
    networks). Businesses with name + own website only; social
    pages, IP hosts and public institutions are excluded."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(raw)
    companies, seen = [], set()
    for el in root:
        if el.tag not in ("node", "way", "relation"):
            continue
        tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
        name = (tags.get("name") or "").strip()
        website = (tags.get("website") or
                   tags.get("contact:website") or "").strip()
        business = (tags.get("man_made") == "works" or any(
            k in tags for k in ("industrial", "craft", "shop",
                                "office", "amenity")))
        if not name or not website or not business:
            continue
        if tags.get("amenity") in SKIP_AMENITIES or \
                tags.get("office") == "government":
            continue
        if website.startswith("www."):
            website = "https://" + website
        if not website.startswith(("http://", "https://")):
            continue
        host = (urllib.parse.urlsplit(website).hostname or "")
        key = host.lower().removeprefix("www.")
        if not host or key in seen or key in SOCIAL_HOSTS \
                or key.endswith(".business.site") \
                or re.fullmatch(r"[\d.]+", host):
            continue
        seen.add(key)
        companies.append({
            "name": name, "website": website, "host": key,
            "sector": tags.get("industrial") or tags.get("craft")
            or tags.get("shop") or tags.get("office") or "company",
            "source": "openstreetmap-map-api",
            "osm_id": f"{el.tag}/{el.get('id')}"})
    return companies


def discover(bbox, sector="manufacturing", transport=None,
             city_bbox=None):
    """Overpass first; OSM map API fallback for the city bbox."""
    transport = transport or _default_transport
    try:
        query = overpass_query(bbox, sector)
        raw, _ = transport(
            OVERPASS_URL,
            data=urllib.parse.urlencode({"data": query}).encode(),
            timeout=12, limit=2_000_000)
        companies = parse_osm(json.loads(
            raw.decode("utf-8", "replace")))
        if companies:
            return companies
    except Exception:
        pass  # fall through to the map API, honestly labeled
    s, w, n, e = city_bbox or bbox
    url = ("https://www.openstreetmap.org/api/0.6/map"
           f"?bbox={w},{s},{e},{n}")
    raw, _ = transport(url, timeout=30, limit=12_000_000)
    return parse_osm_map(raw)


# ---------- public website reading (bounded, robots-aware) ----------
class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.links, self.has_viewport = [], [], False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        if tag == "meta" and a.get("name") == "viewport":
            self.has_viewport = True
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def _robots_allows(base_url, transport):
    robots_url = urllib.parse.urljoin(base_url, "/robots.txt")
    parser = RobotFileParser()
    try:
        raw, _ = transport(robots_url, timeout=5, limit=100_000)
        parser.parse(raw.decode("utf-8", "replace").splitlines())
    except Exception:
        return True  # no robots.txt reachable = no restriction stated
    return parser.can_fetch(USER_AGENT, base_url)


def fetch_site(website, transport=None, delay=0.0):
    """Homepage + up to 3 same-host contact/about pages.
    Returns pages [{url, text, has_viewport}] or raises."""
    transport = transport or _default_transport
    if not _robots_allows(website, transport):
        raise PermissionError("robots.txt disallows")
    host = urllib.parse.urlsplit(website).hostname
    queue, pages, seen = [website], [], set()
    while queue and len(pages) < MAX_PAGES_PER_SITE:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        raw, final = transport(url)
        parser = _Text()
        parser.feed(raw.decode("utf-8", "replace"))
        text = " ".join(" ".join(parser.parts).split())
        pages.append({"url": final, "text": text,
                      "has_viewport": parser.has_viewport})
        for href in parser.links:
            nxt = urllib.parse.urljoin(final, href)
            parts = urllib.parse.urlsplit(nxt)
            if (parts.hostname == host
                    and parts.scheme in ("http", "https")
                    and any(w in parts.path.lower() for w in
                            ("contact", "about", "تواصل", "من-نحن"))
                    and nxt not in seen):
                queue.append(nxt.split("#")[0])
        if delay:
            time.sleep(delay)
    return pages


def email_domain_status(company_host, email):
    """same | cross_unverified | cross_verified.

    A general mailbox on a different domain than the company's
    website (e.g. an agent's mailbox printed on the page) is NOT
    presented as the company's confirmed email: it is flagged,
    scores less, and blocks final acceptance until a documented
    relation is proven (email['domain_relation_verified'])."""
    if not email:
        return "none"
    domain = email["email"].split("@")[-1].lower()
    host = (company_host or "").lower().removeprefix("www.")
    if host and (domain == host or domain.endswith("." + host)
                 or host.endswith("." + domain)):
        return "same"
    if email.get("domain_relation_verified"):
        return "cross_verified"
    return "cross_unverified"


def published_general_email(pages, company_host=None):
    """General mailbox printed on the company's own pages, with
    its source URL. A same-domain mailbox always wins over an
    earlier cross-domain one (agents/partners printed on the
    page). Personal mailboxes never qualify."""
    found = []
    for page in pages:
        for match in EMAIL_RE.findall(page["text"]):
            local = match.split("@")[0].lower()
            if local in GENERAL_MAILBOXES:
                found.append({"email": match.lower(),
                              "source_url": page["url"]})
    if not found:
        return None
    for cand in found:
        cand["domain_status"] = email_domain_status(
            company_host, cand)
    same = [c for c in found if c["domain_status"] == "same"]
    chosen = same[0] if same else found[0]
    if chosen["domain_status"] == "cross_unverified":
        chosen["verification_flag"] = (
            "email domain differs from website domain — "
            "unverified, not a confirmed company email / "
            "دومين الإيميل مختلف عن دومين الموقع — غير متحقق")
    return chosen


def _snippet(text, keyword, width=90):
    idx = text.lower().find(keyword.lower())
    if idx < 0:
        return ""
    start = max(0, idx - width // 2)
    return text[start:idx + len(keyword) + width // 2].strip()


def extract_signals(company, pages):
    """Need signals, each with evidence URL + snippet. No evidence,
    no signal — absence signals name the pages actually checked."""
    signals = []
    profile = company_profile(company, pages)
    all_text = " ".join(p["text"] for p in pages)
    home = pages[0] if pages else {"url": company["website"],
                                   "text": "", "has_viewport": False}
    for kind, score, offer, keywords in SIGNAL_RULES:
        if kind == "insecure_http":
            if company["website"].startswith("http://"):
                signals.append({
                    "kind": kind, "score": score, "offer": offer,
                    "evidence_url": company["website"],
                    "evidence": "الموقع يعمل بـhttp غير المشفر"})
            continue
        if kind == "online_sales_gap":
            # Only a proven public-facing seller/booker, never a
            # tech firm: otherwise no convincing reason exists.
            if pages and profile["public_sales"] \
                    and not profile["is_tech"] \
                    and not any(k in all_text.lower()
                                for k in ORDER_KEYWORDS):
                signals.append({
                    "kind": kind, "score": score, "offer": offer,
                    "evidence_url": home["url"],
                    "evidence": "لا ذكر لطلب أو حجز أونلاين في "
                                f"{len(pages)} صفحة مفحوصة"})
            continue
        if kind == "old_site":
            if profile["is_tech"]:
                continue  # tech firms never get a website offer
            years = [int(y) for y in re.findall(
                r"(?:©|copyright)\D{0,12}(20\d\d)", all_text, re.I)]
            old = [y for y in years if y <= date.today().year - 3]
            if old:
                signals.append({
                    "kind": kind, "score": score, "offer": offer,
                    "evidence_url": home["url"],
                    "evidence": f"حقوق نشر {min(old)} على الموقع"})
            elif pages and not home["has_viewport"]:
                signals.append({
                    "kind": kind, "score": score, "offer": offer,
                    "evidence_url": home["url"],
                    "evidence": "الصفحة الرئيسية بلا viewport "
                                "للهاتف"})
            continue
        for keyword in keywords:
            hit = next((p for p in pages
                        if keyword.lower() in p["text"].lower()), None)
            if hit:
                signals.append({
                    "kind": kind, "score": score, "offer": offer,
                    "evidence_url": hit["url"],
                    "evidence": _snippet(hit["text"], keyword)})
                break
    return [s for s in signals
            if s["evidence"] and s["evidence_url"]]


# ---------- راصد / صائغ / ميزان ----------
def _norm_key(company):
    return (company.get("host") or company.get("name", "")).lower()


def rasid_prospect(company, signals, email, contacted=(),
                   profile=None):
    """Eligibility 0-100 with written reasons; hard rejects first."""
    rejects, reasons = [], []
    profile = profile or {}
    if profile.get("is_tech") and any(
            s["offer"] == "website" for s in signals):
        rejects.append(
            "tech/software company — website offer does not fit / "
            "شركة برمجيات/تقنية، عرض الموقع غير مناسب")
    if any(s["kind"] == "online_sales_gap" for s in signals) \
            and not profile.get("public_sales"):
        rejects.append(
            "online-order gap without proven public sales / "
            "غياب طلب أونلاين بلا نشاط بيع للجمهور مثبت — "
            "لا سبب وجيه يقنع العميل")
    if _norm_key(company) in {_norm_key({"host": c}) if isinstance(c, str)
                              else _norm_key(c) for c in contacted}:
        rejects.append("previously contacted / سبق التواصل معها")
    if not signals:
        rejects.append("no proven need signal / بلا إشارة حاجة مثبتة")
    if not email:
        rejects.append("no published general email / بلا إيميل عام "
                       "منشور على موقعها")
    domain_status = email_domain_status(company.get("host"), email)
    if domain_status == "cross_unverified":
        rejects.append(
            "email domain mismatch unverified / دومين الإيميل "
            "مختلف عن دومين الموقع وغير متحقق — لا قبول نهائي "
            "حتى يثبت")
    signal_points = min(50, sum(s["score"] for s in signals))
    score = signal_points
    reasons.append(f"signals {signal_points}/50: "
                   + ", ".join(s["kind"] for s in signals))
    if email and domain_status == "cross_unverified":
        score += 5
        reasons.append("cross-domain email unverified 5/20 "
                       "(flagged, blocks acceptance)")
    elif email:
        score += 20
        reasons.append("published general email 20/20")
    if company.get("website"):
        score += 15
        reasons.append("public website checked 15/15")
    score += 15
    reasons.append("sector/city fit 15/15")
    return {"score": min(100, score), "reasons": reasons,
            "rejects": rejects, "email_domain_status": domain_status,
            "eligible": not rejects and score >= 50}


def signal_opener(signal):
    """Clean human sentence for the proven signal. The raw
    evidence snippet NEVER enters the draft body; it stays
    internal evidence in the report only."""
    kind = signal["kind"]
    evidence = signal.get("evidence", "")
    if kind == "expansion":
        city = re.search(r"فرع(?:نا)? في ([\u0600-\u06FF ]+?)(?:،|\.|$)",
                         evidence)
        if city:
            return (f"لاحظنا إعلانكم افتتاح فرع في "
                    f"{city.group(1).strip()}")
        return "لاحظنا إعلانكم عن توسع وافتتاح فرع جديد"
    if kind == "hiring_tech":
        return "لاحظنا أنكم توظفون في المجال التقني"
    if kind == "export":
        return "لاحظنا أن منتجاتكم تصل إلى أسواق خارجية"
    if kind == "online_sales_gap":
        return "لم نجد في موقعكم طلباً أو حجزاً أونلاين"
    if kind == "old_site":
        return "لاحظنا أن موقعكم لم يُحدَّث منذ سنوات"
    if kind == "insecure_http":
        return "لاحظنا أن موقعكم يعمل دون تشفير https"
    return "لاحظنا في موقعكم ما يستحق الانتباه"


# Closing per offer: a website draft never carries the security
# report line, and a security draft never carries site preview.
OFFER_CLOSINGS = {
    "security": ("نبدأ بنطاق مكتوب وإذن صريح منكم قبل لمس أي "
                 "نظام، والتقرير خاص وبالعربية والإنجليزية."),
    "protection": ("نبدأ بنطاق مكتوب وإذن صريح منكم قبل لمس أي "
                   "نظام، والتقرير خاص وبالعربية والإنجليزية."),
    "website": ("نبدأ بنطاق مكتوب، ونعرض عليكم معاينة قبل/بعد "
                "قبل أي التزام، والدفع عبر Escrow.com، "
                "وملكية الدومين والمحتوى باسمكم."),
}
# Markers ميزان uses to catch a closing from the wrong offer.
OFFER_CLOSING_MARKERS = {
    "security": ("إذن صريح", "التقرير خاص"),
    "protection": ("إذن صريح", "التقرير خاص"),
    "website": ("معاينة قبل/بعد", "ملكية الدومين"),
}


def saigh_prospect_draft(company, signals):
    """Short Arabic draft opening with a clean sentence for the
    proven signal (never the raw snippet). One offer with its
    own closing, AI disclosure, simple ask, opt-out. sent=False."""
    top = max(signals, key=lambda s: s["score"])
    name, launch, official, unit = OFFERS_TEXT[top["offer"]]
    price = (f"{launch} {unit} سعر إطلاق لأول خمسة عملاء "
             f"(الرسمي {official})" if launch != official
             else f"{launch} {unit}")
    body = (
        f"مرحباً فريق {company['name']}،\n\n"
        "نحن سراب وسند، فريق وكلاء ذكاء اصطناعي يعمل بإشراف "
        f"بشري، ونكتب لكم لأننا {signal_opener(top)}.\n\n"
        f"عرضنا واحد وواضح: {name} بسعر {price}. "
        f"{OFFER_CLOSINGS[top['offer']]}\n\n"
        "إذا يناسبكم، ردّوا على هذه الرسالة بكلمة «مهتم» "
        "ونرسل التفاصيل. وإذا لا يناسبكم، تجاهلوها أو ردّوا "
        "بـ«لا» ولن نتواصل مجدداً.\n\n"
        "سراب وسند")
    return {"company": company["name"], "host": company.get("host"),
            "country": company.get("country"),
            "city": company.get("city"),
            "offer": top["offer"], "signal": top["kind"],
            "signal_score": top["score"],
            "evidence": top.get("evidence"),
            "evidence_url": top.get("evidence_url"),
            "body": body, "sent": False,
            "needs_approval": True}


def mizan_prospect_judge(company, signals, email, draft,
                         profile=None):
    """Final judge. Rejects unproven claims, pressure, missing
    disclosure/opt-out, invented email, any sent draft, and an
    offer that does not fit the company's nature."""
    problems = []
    profile = profile or {}
    if profile.get("is_tech") and draft.get("offer") == "website":
        problems.append(
            "website offer to a tech/software company — "
            "offer does not fit the business")
    if draft.get("signal") == "online_sales_gap" \
            and not profile.get("public_sales"):
        problems.append(
            "online-order gap without proven public sales — "
            "no convincing reason for the client")
    if draft.get("sent") is not False:
        problems.append("draft marked sent — forbidden in this build")
    if not signals or any(not s.get("evidence")
                          or not s.get("evidence_url")
                          for s in signals):
        problems.append("signal without evidence")
    if not email or not email.get("source_url"):
        problems.append("email without published source")
    elif email["email"].split("@")[0] not in GENERAL_MAILBOXES:
        problems.append("personal mailbox — general only")
    if email and email_domain_status(
            company.get("host"), email) == "cross_unverified":
        problems.append(
            "email domain mismatch unverified — not a confirmed "
            "company email")
    body = draft.get("body", "")
    for s in signals or []:
        evidence = (s.get("evidence") or "").strip()
        if len(evidence) >= 25 and evidence in body:
            problems.append("raw evidence snippet pasted into draft")
            break
    if "صفحة مفحوصة" in body:
        problems.append("internal checking language in draft")
    markers = OFFER_CLOSING_MARKERS.get(draft.get("offer"), ())
    if markers and not all(m in body for m in markers):
        problems.append("closing does not match the chosen offer")
    for other, other_markers in OFFER_CLOSING_MARKERS.items():
        if other == draft.get("offer"):
            continue
        if draft.get("offer") == "website" and \
                "التقرير خاص" in body:
            problems.append("security closing inside website draft")
            break
        if draft.get("offer") in ("security", "protection") and \
                "معاينة قبل/بعد" in body:
            problems.append("website closing inside security draft")
            break
    if "وكلاء ذكاء اصطناعي" not in body:
        problems.append("missing AI disclosure")
    if "لن نتواصل مجدداً" not in body:
        problems.append("missing opt-out line")
    for banned in BANNED_CLAIMS:
        if banned in body:
            problems.append(f"banned claim/pressure: {banned}")
    name, launch, official, _ = OFFERS_TEXT[draft["offer"]]
    if str(launch) not in body:
        problems.append("price does not match official offer")
    critic = Q.fierce_critic(company, signals, email, draft,
                             profile=profile)
    for objection in critic["fatal"]:
        problems.append("fierce critic fatal: "
                        + objection["objection"])
    if problems:
        return "reject", "; ".join(problems)
    return "accept", ("signal proven, published general email, "
                      "AI disclosed, one honest offer, opt-out, "
                      "sent=False pending approval")


# ---------- future send gate (policy only, no sender) ----------
def can_send(history, today, *, approved, sender, stopped=False):
    """history = ISO dates of past sends. Pure policy check for a
    future approved sender; this build never sends."""
    if not SEND_POLICY["live_sender"]:
        return False, "no live sender in this build / لا مرسِل حي"
    if stopped:
        return False, "stopped after bounce/complaint/refusal"
    if not approved:
        return False, "approval required before each batch"
    if sender != SEND_POLICY["sender"]:
        return False, "second mailbox only"
    today = date.fromisoformat(today) if isinstance(today, str) \
        else today
    past = [date.fromisoformat(d) if isinstance(d, str) else d
            for d in history]
    if sum(1 for d in past if d == today) >= SEND_POLICY["max_per_day"]:
        return False, "daily limit 2"
    week_ago = today - timedelta(days=7)
    if sum(1 for d in past if week_ago < d <= today) \
            >= SEND_POLICY["max_per_week"]:
        return False, "weekly limit 5"
    return True, "within policy"


# ---------- one dry-run cycle ----------
def load_contacted(root=ROOT):
    path = Path(root) / "work" / "prospecting_contacted.json"
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))
    return rows if isinstance(rows, list) else []


def _check_one(company, transport, contacted, advisor):
    row = {"name": company["name"], "host": company.get("host"),
           "website": company["website"],
           "country": company.get("country"),
           "city": company.get("city")}
    try:
        pages = fetch_site(company["website"], transport=transport)
    except Exception as exc:
        row.update({"decision": "reject",
                    "reasons": [f"site unreachable/robots: "
                                f"{type(exc).__name__}"]})
        return row, None
    signals = extract_signals(company, pages)
    profile = company_profile(company, pages)
    email = published_general_email(pages, company.get("host"))
    scored = rasid_prospect(company, signals, email, contacted,
                            profile=profile)
    row.update({"signals": signals, "rasid": scored,
                "profile": profile,
                "email_published": bool(email),
                "email_domain_status": scored["email_domain_status"],
                "email_source": email["source_url"] if email else None})
    if not scored["eligible"]:
        row["decision"] = "reject"
        row["reasons"] = scored["rejects"]
        return row, None
    draft = saigh_prospect_draft(company, signals)
    if advisor is not None:
        try:
            pick = advisor([s["offer"] for s in signals])
            if pick in OFFERS_TEXT and pick != draft["offer"]:
                chosen = [s for s in signals if s["offer"] == pick]
                if chosen:
                    draft = saigh_prospect_draft(company, chosen)
        except Exception:
            pass
    draft, fixes = Q.self_correct_draft(draft, signals,
                                        OFFER_CLOSINGS)
    decision, reason = mizan_prospect_judge(
        company, signals, email, draft, profile=profile)
    row.update({"decision": decision, "mizan_reason": reason})
    if decision != "accept":
        row["reasons"] = [reason]
        return row, None
    draft["email"] = email["email"]
    draft["email_source"] = email["source_url"]
    draft["email_domain_status"] = scored["email_domain_status"]
    draft["score"] = scored["score"]
    critic = Q.fierce_critic(company, signals, email, draft,
                             profile=profile)
    draft["tier"] = critic["tier"]
    draft["critic_objections"] = critic["objections"]
    draft["self_corrections"] = fixes
    draft["claims"] = [
        Q.claim(f"signal {draft['signal']}: {draft['evidence']}",
                kind="fact", evidence_url=draft["evidence_url"]),
        Q.claim("reply or purchase is possible, never promised",
                kind="expectation")]
    draft["unknowns"] = {
        "decision_maker": Q.unknown(
            "only a published general mailbox is known"),
        "budget": Q.unknown("never guessed from company size"),
        "reply_probability": Q.unknown(
            "no measured base rate yet")}
    row["tier"] = critic["tier"]
    return row, draft


def run_prospecting(companies, *, root=ROOT, transport=None,
                    contacted=None, write=True, now=None,
                    advisor=None, max_checked=MAX_CHECKED,
                    max_targeted=MAX_TARGETED, workers=1):
    """Check companies, rank accepted drafts by score, cap them.
    Drafts only. Advisor (Groq/Gemini via brain) may only pick
    an offer; rules decide, invalid advisor answers ignored."""
    root = Path(root)
    contacted = load_contacted(root) if contacted is None else contacted
    checked = list(companies)[:max_checked]
    if workers and workers > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pairs = list(pool.map(
                lambda c: _check_one(c, transport, contacted,
                                     advisor), checked))
    else:
        pairs = [_check_one(c, transport, contacted, advisor)
                 for c in checked]
    results = [r for r, _ in pairs]
    drafts = sorted((d for _, d in pairs if d),
                    key=lambda d: (-d["score"],
                               -d.get("signal_score", 0)))[:max_targeted]
    kept = {id(d) for d in drafts}
    rejected = []
    for row, draft in pairs:
        if draft is not None and id(draft) not in kept:
            row = dict(row, decision="reject",
                       reasons=[f"below top-{max_targeted} ranked "
                                "drafts"])
        if row["decision"] != "accept" or (
                draft is not None and id(draft) not in kept):
            rejected.append(row)
        report = {
        "at": now or date.today().isoformat(),
        "dry_run": True, "sent": 0,
        "counts": {"checked": len(checked),
                   "eligible_drafts": len(drafts),
                   "rejected": len(rejected)},
        "drafts": drafts, "results": results,
        "send_policy": SEND_POLICY,
        "brains": "deterministic rules; Groq/Gemini optional "
                  "advisors only, quota-guarded in brain.py",
    }
    if write:
        out = root / "work" / "results" / "prospecting-latest.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False,
                                  indent=2) + "\n",
                       encoding="utf-8")
        md = root / "work" / "results" / "prospecting-latest.md"
        lines = ["# صيد عملاء بالإشارات — تقرير جاف (بلا إرسال)",
                 f"فُحص {len(checked)}، مسودات مقبولة "
                 f"{len(drafts)}، مرفوض {len(rejected)}، "
                 "أُرسل 0.", ""]
        for d in drafts:
            lines.append(f"- {d['company']} ({d['score']}/100) "
                         f"إشارة {d['signal']}، عرض {d['offer']}، "
                         f"إيميل {d.get('email')} "
                         f"({d.get('email_domain_status')})، "
                         "sent=False بانتظار موافقة")
            lines += ["", f"### مسودة {d['company']}", "",
                      d["body"], ""]
        for r in rejected:
            lines.append(f"- مرفوض {r['name']}: "
                         + "; ".join(r.get("reasons", [])))
        md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        report["result_file"] = str(out.relative_to(root))
    return report



# ---------- Middle East wide search (Mohammed, 2026-12-24) ----------
# "كل عميل محتمل" = wide organized coverage, not an impossible
# census: Wikidata businesses with an official website per
# country + OpenStreetMap businesses in major cities, deduped,
# interleaved by country, checked with strict offer-fit rules.
# Drafts only, zero sending. Coverage limits are reported.
MIDDLE_EAST = (
    ("فلسطين", "Palestine", "Q219060",
     (("نابلس", 32.22, 35.26), ("رام الله", 31.90, 35.20),
      ("الخليل", 31.53, 35.09))),
    ("الأردن", "Jordan", "Q810",
     (("عمّان", 31.96, 35.93), ("إربد", 32.55, 35.85))),
    ("مصر", "Egypt", "Q79",
     (("القاهرة", 30.04, 31.24), ("الإسكندرية", 31.20, 29.92))),
    ("السعودية", "Saudi Arabia", "Q851",
     (("الرياض", 24.71, 46.67), ("جدة", 21.49, 39.19),
      ("الدمام", 26.42, 50.10))),
    ("الإمارات", "UAE", "Q878",
     (("دبي", 25.20, 55.27), ("أبو ظبي", 24.45, 54.38),
      ("الشارقة", 25.35, 55.42))),
    ("قطر", "Qatar", "Q846", (("الدوحة", 25.29, 51.53),)),
    ("الكويت", "Kuwait", "Q817",
     (("مدينة الكويت", 29.38, 47.99),)),
    ("عُمان", "Oman", "Q842", (("مسقط", 23.59, 58.41),)),
    ("البحرين", "Bahrain", "Q398", (("المنامة", 26.23, 50.59),)),
    ("لبنان", "Lebanon", "Q822",
     (("بيروت", 33.89, 35.50), ("طرابلس", 34.43, 35.84))),
    ("العراق", "Iraq", "Q796",
     (("بغداد", 33.31, 44.36), ("البصرة", 30.51, 47.78),
      ("أربيل", 36.19, 44.01))),
)
EXCLUDED_ORG_KEYWORDS = (
    "بنك", "bank", "مصرف", "جامعة", "university", "وزارة", "ministry",
    "بورصة", "stock exchange", "اتحاد", "federation",
    "مدرسة", "school", "كلية", "college", "حكومة",
    "government", "بلدية", "municipality", "نادي", "club")


def _excluded_org(name):
    low = (name or "").lower()
    return any(k in low for k in EXCLUDED_ORG_KEYWORDS)


def discover_wikidata(country_ar, qid, *, limit=80, transport=None):
    """Businesses in a country with an official website, from
    Wikidata (public, no key). Banks/universities/government/
    sport bodies excluded by name."""
    transport = transport or _default_transport
    query = (
        "SELECT ?itemLabel ?website ?hqLabel WHERE {"
        " VALUES ?type { wd:Q4830453 wd:Q6881511 wd:Q783794"
        " wd:Q891723 }"
        f" ?item wdt:P17 wd:{qid}; wdt:P856 ?website;"
        " wdt:P31 ?type. OPTIONAL { ?item wdt:P159 ?hq. }"
        ' SERVICE wikibase:label { bd:serviceParam'
        ' wikibase:language "ar,en". } }'
        f" LIMIT {int(limit)}")
    url = ("https://query.wikidata.org/sparql?format=json&query="
           + urllib.parse.quote(query))
    raw, _ = transport(url, timeout=40, limit=4_000_000)
    rows = json.loads(raw.decode("utf-8", "replace"))[
        "results"]["bindings"]
    companies, seen = [], set()
    for r in rows:
        name = r.get("itemLabel", {}).get("value", "").strip()
        website = r.get("website", {}).get("value", "").strip()
        if not name or not website.startswith(("http://", "https://")):
            continue
        if _excluded_org(name):
            continue
        host = (urllib.parse.urlsplit(website).hostname or "")
        key = host.lower().removeprefix("www.")
        if not host or key in seen or key in SOCIAL_HOSTS:
            continue
        seen.add(key)
        companies.append({
            "name": name, "website": website, "host": key,
            "country": country_ar,
            "city": r.get("hqLabel", {}).get("value"),
            "sector": "company", "source": "wikidata"})
    return companies


def _city_bbox(lat, lon):
    return (lat - 0.015, lon - 0.02, lat + 0.015, lon + 0.02)


def gather_middle_east(*, transport=None, wikidata_limit=80,
                       osm=True):
    """All discovered companies + per-country coverage counts.
    Source failures are recorded, never hidden."""
    coverage, by_country = {}, {}
    for country_ar, _en, qid, cities in MIDDLE_EAST:
        found, errors = [], []
        try:
            found += discover_wikidata(
                country_ar, qid, limit=wikidata_limit,
                transport=transport)
        except Exception as exc:
            errors.append(f"wikidata:{type(exc).__name__}")
        if osm:
            for city_ar, lat, lon in cities:
                try:
                    rows = discover(_city_bbox(lat, lon), "all",
                                    transport=transport,
                                    city_bbox=_city_bbox(lat, lon))
                    for row in rows:
                        if _excluded_org(row["name"]):
                            continue
                        row = dict(row, country=country_ar,
                                   city=city_ar)
                        found.append(row)
                except Exception as exc:
                    errors.append(
                        f"osm-{city_ar}:{type(exc).__name__}")
        dedup, seen = [], set()
        for row in found:
            if row["host"] in seen:
                continue
            seen.add(row["host"])
            dedup.append(row)
        by_country[country_ar] = dedup
        coverage[country_ar] = {
            "discovered_with_website": len(dedup),
            "cities": [c[0] for c in cities],
            "source_errors": errors}
    # Interleave by country so the check cap covers every country.
    companies, idx = [], 0
    while True:
        added = False
        for country_ar, _e, _q, _c in MIDDLE_EAST:
            rows = by_country[country_ar]
            if idx < len(rows):
                companies.append(rows[idx])
                added = True
        if not added:
            break
        idx += 1
    return companies, coverage


def run_middle_east(*, root=ROOT, transport=None, contacted=None,
                    max_checked=300, max_targeted=30, workers=8,
                    write=True, gather=None):
    """Wide Middle East dry search: drafts only, sent=0 always."""
    root = Path(root)
    companies, coverage = (gather or gather_middle_east)(
        transport=transport)
    contacted = load_contacted(root) if contacted is None else contacted
    excluded_hosts = {
        (_norm_key(c) if isinstance(c, dict)
         else str(c).lower()) for c in contacted} | {"adham.ps"}
    companies = [c for c in companies
                 if c["host"] not in excluded_hosts]
    report = run_prospecting(
        companies, root=root, transport=transport,
        contacted=contacted, write=False,
        max_checked=max_checked, max_targeted=max_targeted,
        workers=workers)
    checked_by_country = {}
    for row in report["results"]:
        checked_by_country[row.get("country")] = \
            checked_by_country.get(row.get("country"), 0) + 1
    for country, cov in coverage.items():
        cov["checked"] = checked_by_country.get(country, 0)
        cov["accepted_drafts"] = sum(
            1 for d in report["drafts"]
            if d.get("country") == country)
    from collections import Counter
    reject_reasons = Counter()
    for row in report["results"]:
        if row["decision"] == "reject":
            for reason in row.get("reasons", []):
                reject_reasons[reason.split(":")[0][:80]] += 1
    report["region"] = "middle_east"
    report["coverage"] = coverage
    report["reject_reason_counts"] = dict(reject_reasons)
    report["coverage_limits"] = (
        "Wikidata businesses with official websites + OSM "
        "businesses in major-city centres only; not a census of "
        "every company. Sites that block/timeout, lack a "
        "same-domain published general email, or show no proven "
        "need signal are rejected with reasons.")
    if write:
        out_dir = root / "work" / "results"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "prospecting-middle-east-latest.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        lines = ["# صيد عملاء الشرق الأوسط — مسودات فقط، أُرسل 0",
                 f"اكتُشف {len(companies)} شركة بموقع بعد الاستبعاد، "
                 f"فُحص {report['counts']['checked']}، مسودات "
                 f"مقبولة {len(report['drafts'])} مرتبة بالأقوى، "
                 f"مرفوض {report['counts']['rejected']}.",
                 "", "حدود التغطية: " + report["coverage_limits"],
                 "", "## التغطية لكل دولة"]
        for country, cov in coverage.items():
            lines.append(
                f"- {country}: اكتُشف "
                f"{cov['discovered_with_website']}، فُحص "
                f"{cov['checked']}، مقبولة "
                f"{cov['accepted_drafts']}، مدن "
                + "، ".join(cov["cities"])
                + (f"، أخطاء مصادر {cov['source_errors']}"
                   if cov["source_errors"] else ""))
        lines += ["", "## أسباب الرفض (أعداد)"]
        for reason, n in reject_reasons.most_common():
            lines.append(f"- {n} × {reason}")
        lines += ["", "## المسودات المقبولة مرتبة بالأقوى"]
        for i, d in enumerate(report["drafts"], 1):
            lines += [
                f"### {i}. {d['company']} — {d.get('country')}"
                f" / {d.get('city') or '؟'} ({d['score']}/100)",
                f"- الإشارة: {d['signal']} | العرض: {d['offer']}",
                f"- الدليل: {d.get('evidence')} "
                f"({d.get('evidence_url')})",
                f"- الإيميل: {d.get('email')} "
                f"(مصدره {d.get('email_source')})",
                "- sent=False بانتظار موافقة محمد", "", d["body"], ""]
        (out_dir / "prospecting-middle-east-latest.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8")
    return report



# ---------- fierce-critic re-screen + autonomous cadence ----------
def rescreen_drafts(report):
    """Re-judge saved drafts with the fierce critic (rule 7).
    Strong stays ready for Mohammed; weak is labeled not-ready;
    fatal falls with its reason. No refetch, no sending."""
    profiles = {r.get("host"): r.get("profile") or {}
                for r in report.get("results", [])}
    strong, weak, fallen = [], [], []
    for draft in report.get("drafts", []):
        company = {"name": draft["company"],
                   "host": draft.get("host")}
        signals = [{"kind": draft["signal"],
                    "evidence": draft.get("evidence"),
                    "evidence_url": draft.get("evidence_url")}]
        email = {"email": draft.get("email"),
                 "source_url": draft.get("email_source")}
        critic = Q.fierce_critic(
            company, signals, email, draft,
            profile=profiles.get(draft.get("host"), {}))
        draft = dict(draft, tier=critic["tier"],
                     critic_objections=critic["objections"])
        if critic["tier"] == "strong":
            strong.append(draft)
        elif critic["tier"] == "weak":
            weak.append(draft)
        else:
            fallen.append(dict(
                draft, fall_reason="؛ ".join(
                    o["objection"] for o in critic["fatal"])))
    return {"strong": strong, "weak": weak, "fallen": fallen}


def apply_rescreen(root=ROOT):
    """Update the saved Middle East report in place after the
    fierce-critic re-screen; brief in the no-filler format."""
    root = Path(root)
    path = root / "work" / "results" / \
        "prospecting-middle-east-latest.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    screened = rescreen_drafts(report)
    report["drafts"] = screened["strong"]
    report["weak_drafts"] = screened["weak"]
    report["fallen_drafts"] = screened["fallen"]
    report["counts"]["eligible_drafts"] = len(screened["strong"])
    report["counts"]["weak_drafts"] = len(screened["weak"])
    report["counts"]["fallen_drafts"] = len(screened["fallen"])
    report["quality_brief"] = Q.brief(
        f"من 30 مسودة بقي {len(screened['strong'])} قوية فعلاً، "
        f"{len(screened['weak'])} ضعيفة، وسقط "
        f"{len(screened['fallen'])} بالناقد الشرس؛ أُرسل 0.",
        ["http لحاله سبب ضعيف: تفعيل https كبسة مجانية "
         "ما بتبرر 150 بالشهر",
         "غياب طلب أونلاين ما بيقنع شركة ذخائر/عقارية/"
         "أدوية/استثمار",
         "القوي: توظيف تقني، توسع، أو بيع للجمهور بلا طلب"],
        "اعرض القوية على محمد أولاً، والضعيفة ما تنبعت "
        "قبل سبب أقوى")
    path.write_text(json.dumps(report, ensure_ascii=False,
                               indent=2) + "\n", encoding="utf-8")
    md = root / "work" / "results" / \
        "prospecting-middle-east-latest.md"
    lines = ["# صيد عملاء الشرق الأوسط — بعد الناقد الشرس، أُرسل 0",
             "", report["quality_brief"], "",
             "## القوية فعلاً (جاهزة لموافقة محمد)"]
    for i, d in enumerate(screened["strong"], 1):
        lines += [f"### {i}. {d['company']} — {d.get('country')}"
                  f" ({d['score']}/100)",
                  f"- بالبلدي: {Q.plain(d['signal'])}",
                  f"- الدليل: {d.get('evidence')} "
                  f"({d.get('evidence_url')})",
                  f"- الإيميل: {d.get('email')} "
                  f"(مصدره {d.get('email_source')})",
                  "- sent=False بانتظار موافقة محمد", "",
                  d["body"], ""]
    lines += ["## الضعيفة (ما تنبعت قبل سبب أقوى)"]
    for d in screened["weak"]:
        lines.append(
            f"- {d['company']} ({d.get('country')}, "
            f"{d['score']}/100, {d['signal']}): "
            + d["critic_objections"][0]["objection"])
    lines += ["", "## الساقطة بالناقد الشرس"]
    for d in screened["fallen"]:
        lines.append(f"- {d['company']} ({d.get('country')}): "
                     + d["fall_reason"])
    lines += ["", "حدود التغطية: "
              + report.get("coverage_limits", "")]
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


# Autonomous cadence: the brain wakes every 30 minutes token-free;
# prospecting itself runs at most weekly, or sooner only when
# strong drafts run low and at least a day passed — never a
# hammer on company sites, never a sender, sent=False always.
AUTONOMOUS_MIN_STRONG = 5
AUTONOMOUS_WEEKLY_DAYS = 7
AUTONOMOUS_MIN_GAP_DAYS = 1


def prospecting_due(state, today):
    """state = {last_run: ISO date|None, strong: int}."""
    last = state.get("last_run")
    if not last:
        return True, "never run autonomously"
    age = (today - date.fromisoformat(last)).days
    if age >= AUTONOMOUS_WEEKLY_DAYS:
        return True, f"weekly cadence ({age} days)"
    if state.get("strong", 0) < AUTONOMOUS_MIN_STRONG \
            and age >= AUTONOMOUS_MIN_GAP_DAYS:
        return True, (f"strong drafts low "
                      f"({state.get('strong', 0)}<"
                      f"{AUTONOMOUS_MIN_STRONG})")
    return False, f"not due (age {age}d, strong " \
                  f"{state.get('strong', 0)})"


def maybe_run_autonomous(root=ROOT, *, today=None, runner=None):
    """Called by the scheduled brain cycle. Drafts only; the
    runner is injectable for tests, default is the real Middle
    East search followed by the fierce-critic re-screen."""
    root = Path(root)
    today = today or date.today()
    state_path = root / "work" / "prospecting_state.json"
    state = (json.loads(state_path.read_text(encoding="utf-8"))
             if state_path.exists() else {})
    due, why = prospecting_due(state, today)
    if not due:
        return {"ran": False, "reason": why, "sent": 0,
                "strong": state.get("strong", 0)}
    if runner is None:
        def runner():
            run_middle_east(root=root, max_checked=150,
                            max_targeted=30, workers=8)
            return apply_rescreen(root)
    report = runner()
    strong = len(report.get("drafts", []))
    state = {"last_run": today.isoformat(), "strong": strong,
             "sent": 0}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False)
                          + "\n", encoding="utf-8")
    return {"ran": True, "reason": why, "sent": 0,
            "strong": strong,
            "brief": report.get("quality_brief")}


# Nablus governorate bbox (south, west, north, east).
NABLUS_BBOX = (32.05, 35.15, 32.35, 35.45)
NABLUS_CITY_BBOX = (32.20, 35.24, 32.24, 35.29)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sector", default="manufacturing")
    ap.add_argument("--region", default="nablus",
                    choices=("nablus", "middle-east"))
    ap.add_argument("--city", default="Nablus",
                    help="only Nablus bbox is wired in this build")
    args = ap.parse_args(argv)
    if args.region == "middle-east":
        report = run_middle_east()
        print(json.dumps({"coverage": report["coverage"],
                          **report["counts"], "sent": 0,
                          "drafts": [{"company": d["company"],
                                      "country": d.get("country"),
                                      "score": d["score"],
                                      "signal": d["signal"]}
                                     for d in report["drafts"]]},
                         ensure_ascii=False, indent=2))
        return report
    if args.city.lower() != "nablus":
        raise SystemExit("only Nablus is configured; add a bbox "
                         "deliberately before widening")
    companies = discover(NABLUS_BBOX, args.sector,
                         city_bbox=NABLUS_CITY_BBOX)
    report = run_prospecting(companies)
    print(json.dumps({"discovered_with_website": len(companies),
                      **report["counts"], "sent": 0,
                      "drafts": [{"company": d["company"],
                                  "score": d["score"],
                                  "signal": d["signal"],
                                  "offer": d["offer"]}
                                 for d in report["drafts"]]},
                     ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    main()
