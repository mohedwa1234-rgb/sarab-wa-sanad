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
     ("وظائف", "توظيف", "careers", "we are hiring", "انضم لفريق",
      "مطور برمجيات", "software developer", "مهندس برمجيات")),
    ("expansion", 25, "security",
     ("فرع جديد", "افتتاح فرع", "توسع", "new branch", "opening soon",
      "قريباً الافتتاح", "خط إنتاج جديد", "new production line")),
    ("export", 20, "security",
     ("تصدير", "export", "international markets", "أسواق عالمية",
      "وكلاء في", "distributors")),
    ("online_sales_gap", 15, "website",
     ()),  # absence signal, handled separately
    ("old_site", 15, "website",
     ()),  # copyright-year / viewport evidence, handled separately
    ("insecure_http", 20, "security",
     ()),  # scheme evidence, handled separately
)
ORDER_KEYWORDS = ("اطلب", "طلب أونلاين", "احجز", "حجز", "order online",
                  "book now", "add to cart", "سلة", "متجر", "shop now")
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
            if pages and not any(k in all_text.lower()
                                 for k in ORDER_KEYWORDS):
                signals.append({
                    "kind": kind, "score": score, "offer": offer,
                    "evidence_url": home["url"],
                    "evidence": "لا ذكر لطلب أو حجز أونلاين في "
                                f"{len(pages)} صفحة مفحوصة"})
            continue
        if kind == "old_site":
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


def rasid_prospect(company, signals, email, contacted=()):
    """Eligibility 0-100 with written reasons; hard rejects first."""
    rejects, reasons = [], []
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
            "offer": top["offer"], "signal": top["kind"],
            "body": body, "sent": False,
            "needs_approval": True}


def mizan_prospect_judge(company, signals, email, draft):
    """Final judge. Rejects unproven claims, pressure, missing
    disclosure/opt-out, invented email, or any sent draft."""
    problems = []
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


def run_prospecting(companies, *, root=ROOT, transport=None,
                    contacted=None, write=True, now=None,
                    advisor=None):
    """Check <=20, target <=10, drafts only. Advisor (Groq/Gemini
    via brain) may only pick an offer index; rules decide and an
    invalid advisor answer is ignored."""
    root = Path(root)
    contacted = load_contacted(root) if contacted is None else contacted
    checked = list(companies)[:MAX_CHECKED]
    results, drafts, rejected = [], [], []
    for company in checked:
        row = {"name": company["name"], "host": company.get("host"),
               "website": company["website"]}
        try:
            pages = fetch_site(company["website"],
                               transport=transport)
        except Exception as exc:
            row.update({"decision": "reject",
                        "reasons": [f"site unreachable/robots: "
                                    f"{type(exc).__name__}"]})
            rejected.append(row)
            results.append(row)
            continue
        signals = extract_signals(company, pages)
        email = published_general_email(pages, company.get("host"))
        scored = rasid_prospect(company, signals, email, contacted)
        row.update({"signals": signals, "rasid": scored,
                    "email_published": bool(email),
                    "email_domain_status": scored[
                        "email_domain_status"],
                    "email_source": email["source_url"]
                    if email else None})
        if not scored["eligible"] or len(drafts) >= MAX_TARGETED:
            row["decision"] = "reject"
            row["reasons"] = scored["rejects"] or ["target cap 10"]
            rejected.append(row)
            results.append(row)
            continue
        draft = saigh_prospect_draft(company, signals)
        if advisor is not None:
            try:
                pick = advisor([s["offer"] for s in signals])
                if pick in OFFERS_TEXT and pick != draft["offer"]:
                    chosen = [s for s in signals
                              if s["offer"] == pick]
                    if chosen:
                        draft = saigh_prospect_draft(company, chosen)
            except Exception:
                pass  # rules draft stands; advisor never blocks
        decision, reason = mizan_prospect_judge(
            company, signals, email, draft)
        row.update({"decision": decision, "mizan_reason": reason})
        if decision == "accept":
            draft["email"] = email["email"]
            draft["email_source"] = email["source_url"]
            draft["email_domain_status"] = scored[
                "email_domain_status"]
            draft["score"] = scored["score"]
            drafts.append(draft)
        else:
            row["reasons"] = [reason]
            rejected.append(row)
        results.append(row)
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


# Nablus governorate bbox (south, west, north, east).
NABLUS_BBOX = (32.05, 35.15, 32.35, 35.45)
NABLUS_CITY_BBOX = (32.20, 35.24, 32.24, 35.29)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sector", default="manufacturing")
    ap.add_argument("--city", default="Nablus",
                    help="only Nablus bbox is wired in this build")
    args = ap.parse_args(argv)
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
