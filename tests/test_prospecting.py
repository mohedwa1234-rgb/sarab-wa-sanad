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

    def test_no_raw_snippet_in_draft_clean_opener(self):
        pages = [{"url": "https://example.ps/",
                  "text": "لنا لعملاء جدد. فرع رام الله توسعت "
                          "آفاقنا مع افتتاح فرعنا في رام الله، "
                          "وهو خطوة استراتيجية نحو تعزيز. "
                          "info@example.ps © 2026",
                  "has_viewport": True}]
        signals = P.extract_signals(COMPANY, pages)
        draft = P.saigh_prospect_draft(COMPANY, signals)
        self.assertIn("لاحظنا إعلانكم افتتاح فرع في رام الله",
                      draft["body"])
        self.assertNotIn("توسعت آفاقنا", draft["body"])
        self.assertNotIn(signals[0]["evidence"], draft["body"])
        # ميزان rejects a draft with the raw snippet pasted back.
        bad = dict(draft, body=draft["body"] + signals[0]["evidence"])
        decision, reason = P.mizan_prospect_judge(
            COMPANY, signals, P.published_general_email(
                pages, COMPANY["host"]), bad)
        self.assertEqual(decision, "reject")
        self.assertIn("raw evidence snippet", reason)

    def test_cross_domain_email_flagged_and_blocked(self):
        pages = [{"url": "https://example.ps/",
                  "text": "تصدير إلى أسواق عالمية. وكيلنا "
                          "info@agent.ps © 2026",
                  "has_viewport": True}]
        email = P.published_general_email(pages, COMPANY["host"])
        self.assertEqual(email["domain_status"], "cross_unverified")
        self.assertIn("verification_flag", email)
        signals = P.extract_signals(COMPANY, pages)
        scored = P.rasid_prospect(COMPANY, signals, email)
        self.assertFalse(scored["eligible"])
        self.assertLess(scored["score"], 90)
        draft = P.saigh_prospect_draft(COMPANY, signals)
        decision, reason = P.mizan_prospect_judge(
            COMPANY, signals, email, draft)
        self.assertEqual(decision, "reject")
        self.assertIn("domain mismatch", reason)

    def test_same_domain_email_preferred_over_agent(self):
        pages = [{"url": "https://example.ps/",
                  "text": "وكيلنا info@agent.ps — بيانات الاتصال "
                          "info@example.ps",
                  "has_viewport": True}]
        email = P.published_general_email(pages, COMPANY["host"])
        self.assertEqual(email["email"], "info@example.ps")
        self.assertEqual(email["domain_status"], "same")

    def test_website_closing_matches_offer(self):
        pages = [{"url": "https://example.ps/",
                  "text": "مطعم تجريبي، قائمة طعام ومنتجاتنا. "
                          "info@example.ps © 2026",
                  "has_viewport": True}]
        signals = P.extract_signals(COMPANY, pages)
        draft = P.saigh_prospect_draft(COMPANY, signals)
        self.assertEqual(draft["offer"], "website")
        self.assertIn("لم نجد في موقعكم طلباً أو حجزاً أونلاين",
                      draft["body"])
        self.assertNotIn("صفحة مفحوصة", draft["body"])
        self.assertIn("معاينة قبل/بعد", draft["body"])
        self.assertIn("Escrow.com", draft["body"])
        self.assertIn("ملكية الدومين", draft["body"])
        self.assertNotIn("التقرير خاص", draft["body"])
        email = P.published_general_email(pages, COMPANY["host"])
        profile = P.company_profile(COMPANY, pages)
        self.assertTrue(profile["public_sales"])
        decision, _ = P.mizan_prospect_judge(
            COMPANY, signals, email, draft, profile=profile)
        self.assertEqual(decision, "accept")
        # ميزان rejects the security closing inside a website draft.
        bad = dict(draft, body=draft["body"].replace(
            "معاينة قبل/بعد", "التقرير خاص"))
        decision2, _ = P.mizan_prospect_judge(
            COMPANY, signals, email, bad, profile=profile)
        self.assertEqual(decision2, "reject")

    def test_tech_company_never_website_offer(self):
        # ADHAM case: enterprise software firm, no online order —
        # that is not a need and a website offer convinces nobody.
        company = {"name": "ADHAM Inc.",
                   "website": "https://adham.ps",
                   "host": "adham.ps", "sector": "company"}
        pages = [{"url": "https://adham.ps/",
                  "text": "Enterprise Software & Technology "
                          "Solutions. Custom Software Development, "
                          "Managed Hosting Services, support for "
                          "banks. info@adham.ps © 2020",
                  "has_viewport": True}]
        profile = P.company_profile(company, pages)
        self.assertTrue(profile["is_tech"])
        signals = P.extract_signals(company, pages)
        self.assertFalse(any(s["offer"] == "website"
                             for s in signals))
        email = P.published_general_email(pages, company["host"])
        fake = [{"kind": "online_sales_gap", "score": 15,
                 "offer": "website",
                 "evidence_url": "https://adham.ps/",
                 "evidence": "لا ذكر لطلب أونلاين"}]
        scored = P.rasid_prospect(company, fake, email,
                                  profile=profile)
        self.assertFalse(scored["eligible"])
        draft = P.saigh_prospect_draft(company, fake)
        decision, reason = P.mizan_prospect_judge(
            company, fake, email, draft, profile=profile)
        self.assertEqual(decision, "reject")
        self.assertIn("does not fit", reason)

    def test_online_gap_needs_public_sales_activity(self):
        # B2B factory with no online order: no convincing reason.
        pages = [{"url": "https://example.ps/",
                  "text": "مصنع تجريبي للحديد. info@example.ps "
                          "© 2026",
                  "has_viewport": True}]
        signals = P.extract_signals(COMPANY, pages)
        self.assertFalse(any(s["kind"] == "online_sales_gap"
                             for s in signals))
        profile = P.company_profile(COMPANY, pages)
        self.assertFalse(profile["public_sales"])
        fake = [{"kind": "online_sales_gap", "score": 15,
                 "offer": "website",
                 "evidence_url": "https://example.ps/",
                 "evidence": "لا ذكر لطلب أونلاين"}]
        email = P.published_general_email(pages, COMPANY["host"])
        scored = P.rasid_prospect(COMPANY, fake, email,
                                  profile=profile)
        self.assertFalse(scored["eligible"])
        draft = P.saigh_prospect_draft(COMPANY, fake)
        decision, reason = P.mizan_prospect_judge(
            COMPANY, fake, email, draft, profile=profile)
        self.assertEqual(decision, "reject")
        self.assertIn("no convincing reason", reason)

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


class MiddleEastTest(unittest.TestCase):
    def test_wikidata_parse_excludes_banks_and_universities(self):
        payload = {"results": {"bindings": [
            {"itemLabel": {"value": "مصنع الشرق"},
             "website": {"value": "https://factory-me.ps"},
             "hqLabel": {"value": "نابلس"}},
            {"itemLabel": {"value": "بنك الشرق"},
             "website": {"value": "https://bank-me.ps"}},
            {"itemLabel": {"value": "جامعة الشرق"},
             "website": {"value": "https://uni-me.ps"}},
        ]}}
        def transport(url, data=None, timeout=10, limit=400_000):
            return json.dumps(payload).encode(), url
        rows = P.discover_wikidata("فلسطين", "Q219060",
                                   transport=transport)
        self.assertEqual([r["host"] for r in rows], ["factory-me.ps"])
        self.assertEqual(rows[0]["country"], "فلسطين")
        self.assertEqual(rows[0]["city"], "نابلس")

    def test_middle_east_caps_rank_and_excludes_contacted(self):
        companies, pages = [], {}
        for i in range(6):
            host = f"me{i}.ps"
            companies.append({
                "name": f"شركة {i}", "website": f"https://{host}",
                "host": host, "country": "فلسطين", "city": "نابلس"})
            pages[f"https://{host}"] = (
                "<html><head><meta name='viewport'></head><body>"
                f"تصدير إلى أسواق عالمية info@{host} © 2026"
                "</body></html>")
        companies.append({"name": "ADHAM Inc.",
                          "website": "https://adham.ps",
                          "host": "adham.ps", "country": "فلسطين",
                          "city": "نابلس"})
        coverage = {"فلسطين": {"discovered_with_website": 7,
                                "cities": ["نابلس"],
                                "source_errors": []}}
        with tempfile.TemporaryDirectory() as tmp:
            report = P.run_middle_east(
                root=Path(tmp), transport=transport_for(pages),
                contacted=["me0.ps"], max_checked=10,
                max_targeted=3, workers=2,
                gather=lambda transport=None: (companies, coverage))
            md = (Path(tmp) / "work/results"
                  / "prospecting-middle-east-latest.md")
            self.assertTrue(md.exists())
        self.assertEqual(report["sent"], 0)
        self.assertLessEqual(len(report["drafts"]), 3)
        self.assertTrue(all(d["sent"] is False
                            for d in report["drafts"]))
        hosts = {d["host"] for d in report["drafts"]}
        self.assertNotIn("me0.ps", hosts)
        self.assertNotIn("adham.ps", hosts)
        self.assertEqual(
            report["coverage"]["فلسطين"]["checked"], 5)
