import json
import tempfile
import unittest
from pathlib import Path

from sarab import prospecting as P

COMPANY = {"name": "مصنع تجريبي", "website": "https://example.ps",
           "host": "example.ps", "sector": "manufacturing",
           "source": "synthetic-test"}
PAGES = [{"url": "https://example.ps/",
          "text": "مصنع تجريبي للتصدير إلى أسواق عالمية. "
                  "تواصل info@example.ps © 2026",
          "has_viewport": True}]


def transport_for(pages_by_url):
    def transport(url, data=None, timeout=10, limit=400_000):
        if url.endswith("/robots.txt"):
            return b"User-agent: *\nAllow: /\n", url
        html = pages_by_url[url]
        return html.encode(), url
    return transport


class ProspectingTest(unittest.TestCase):
    def test_parse_osm_ignores_email_tags(self):
        payload = {"elements": [
            {"type": "node", "id": 1, "tags": {
                "name": "مصنع أ", "website": "https://a.ps",
                "email": "owner@a.ps", "man_made": "works"}},
            {"type": "node", "id": 2, "tags": {"name": "بلا موقع"}},
            {"type": "node", "id": 3, "tags": {
                "name": "مكرر", "website": "https://www.a.ps/x"}},
        ]}
        companies = P.parse_osm(payload)
        self.assertEqual(len(companies), 1)
        self.assertNotIn("email", companies[0])

    def test_signal_needs_evidence(self):
        signals = P.extract_signals(COMPANY, PAGES)
        self.assertTrue(signals)
        for s in signals:
            self.assertTrue(s["evidence"])
            self.assertTrue(s["evidence_url"].startswith("https://"))
        kinds = {s["kind"] for s in signals}
        self.assertIn("export", kinds)

    def test_no_signal_rejected(self):
        pages = [{"url": "https://example.ps/",
                  "text": "اطلب أونلاين الآن info@example.ps © 2026",
                  "has_viewport": True}]
        signals = P.extract_signals(COMPANY, pages)
        self.assertEqual(signals, [])
        scored = P.rasid_prospect(
            COMPANY, signals, P.published_general_email(pages))
        self.assertFalse(scored["eligible"])

    def test_invented_or_personal_email_rejected(self):
        pages = [{"url": "https://example.ps/",
                  "text": "تواصل ahmad.owner@example.ps",
                  "has_viewport": True}]
        self.assertIsNone(P.published_general_email(pages))
        signals = P.extract_signals(COMPANY, PAGES)
        draft = P.saigh_prospect_draft(COMPANY, signals)
        decision, _ = P.mizan_prospect_judge(
            COMPANY, signals,
            {"email": "ahmad.owner@example.ps",
             "source_url": "https://example.ps/"}, draft)
        self.assertEqual(decision, "reject")

    def test_duplicate_contacted_rejected(self):
        signals = P.extract_signals(COMPANY, PAGES)
        email = P.published_general_email(PAGES)
        scored = P.rasid_prospect(COMPANY, signals, email,
                                  contacted=["example.ps"])
        self.assertFalse(scored["eligible"])
        self.assertTrue(any("previously" in r
                            for r in scored["rejects"]))

    def test_draft_disclosure_optout_and_sent_false(self):
        signals = P.extract_signals(COMPANY, PAGES)
        draft = P.saigh_prospect_draft(COMPANY, signals)
        self.assertFalse(draft["sent"])
        self.assertIn("وكلاء ذكاء اصطناعي", draft["body"])
        self.assertIn("لن نتواصل مجدداً", draft["body"])
        email = P.published_general_email(PAGES)
        decision, _ = P.mizan_prospect_judge(
            COMPANY, signals, email, draft)
        self.assertEqual(decision, "accept")

    def test_mizan_rejects_no_disclosure_and_pressure(self):
        signals = P.extract_signals(COMPANY, PAGES)
        email = P.published_general_email(PAGES)
        draft = P.saigh_prospect_draft(COMPANY, signals)
        draft["body"] = draft["body"].replace(
            "فريق وكلاء ذكاء اصطناعي", "فريقنا")
        decision, reason = P.mizan_prospect_judge(
            COMPANY, signals, email, draft)
        self.assertEqual(decision, "reject")
        self.assertIn("disclosure", reason)
        draft2 = P.saigh_prospect_draft(COMPANY, signals)
        draft2["body"] += " نضمن النتيجة، اليوم فقط!"
        decision2, _ = P.mizan_prospect_judge(
            COMPANY, signals, email, draft2)
        self.assertEqual(decision2, "reject")

    def test_send_policy_limits_and_no_live_sender(self):
        ok, why = P.can_send([], "2026-12-24", approved=True,
                             sender="second_mailbox_only")
        self.assertFalse(ok)  # no live sender in this build
        self.assertIn("no live sender", why)
        self.assertEqual(P.SEND_POLICY["max_per_week"], 5)
        self.assertEqual(P.SEND_POLICY["max_per_day"], 2)
        self.assertFalse(P.SEND_POLICY["auto_follow_up"])
        self.assertFalse(P.SEND_POLICY["tracking"])

    def test_caps_checked_and_targeted(self):
        html = ("<html><head><meta name='viewport'></head><body>"
                "تصدير عالمي info@x{}.ps © 2026</body></html>")
        companies = []
        pages = {}
        for i in range(25):
            host = f"x{i}.ps"
            companies.append({"name": f"شركة {i}",
                              "website": f"https://{host}",
                              "host": host})
            pages[f"https://{host}"] = html.format(i)
        with tempfile.TemporaryDirectory() as tmp:
            report = P.run_prospecting(
                companies, root=Path(tmp),
                transport=transport_for(pages), contacted=[])
        self.assertEqual(report["counts"]["checked"], 20)
        self.assertLessEqual(report["counts"]["eligible_drafts"], 10)
        self.assertEqual(report["sent"], 0)
        self.assertTrue(all(d["sent"] is False
                            for d in report["drafts"]))

    def test_rules_fallback_no_keys_and_bad_advisor(self):
        html = ("<html><head><meta name='viewport'></head><body>"
                "وظائف مطور برمجيات info@example.ps © 2026"
                "</body></html>")
        with tempfile.TemporaryDirectory() as tmp:
            report = P.run_prospecting(
                [COMPANY], root=Path(tmp),
                transport=transport_for(
                    {"https://example.ps": html}),
                contacted=[],
                advisor=lambda offers: (_ for _ in ()).throw(
                    RuntimeError("quota")))
            saved = json.loads(
                (Path(tmp) / "work/results/prospecting-latest.json")
                .read_text(encoding="utf-8"))
        self.assertEqual(report["counts"]["eligible_drafts"], 1)
        self.assertEqual(saved["sent"], 0)
        self.assertIn("rules", saved["brains"])

    def test_robots_disallow_rejected(self):
        def transport(url, data=None, timeout=10, limit=400_000):
            if url.endswith("/robots.txt"):
                return b"User-agent: *\nDisallow: /\n", url
            raise AssertionError("must not fetch")
        with tempfile.TemporaryDirectory() as tmp:
            report = P.run_prospecting(
                [COMPANY], root=Path(tmp), transport=transport,
                contacted=[])
        self.assertEqual(report["counts"]["eligible_drafts"], 0)
        self.assertEqual(report["counts"]["rejected"], 1)


if __name__ == "__main__":
    unittest.main()


class OsmMapFallbackTest(unittest.TestCase):
    def test_parse_map_excludes_social_and_institutions(self):
        xml = b"""<osm>
        <node id="1"><tag k="name" v="Factory A"/>
          <tag k="man_made" v="works"/>
          <tag k="website" v="https://factory-a.ps"/></node>
        <node id="2"><tag k="name" v="Shop B"/>
          <tag k="shop" v="clothes"/>
          <tag k="website" v="https://www.facebook.com/shopb"/></node>
        <node id="3"><tag k="name" v="School C"/>
          <tag k="amenity" v="school"/>
          <tag k="website" v="https://school.ps"/></node>
        </osm>"""
        companies = P.parse_osm_map(xml)
        self.assertEqual([c["name"] for c in companies], ["Factory A"])
