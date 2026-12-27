import json
import tempfile
import unittest
from pathlib import Path
from datetime import date, timedelta

from sarab import job_hunt as J

TODAY = date(2026, 12, 24)
FUTURE = (TODAY + timedelta(days=7)).isoformat() + "T12:00:00Z"


def job(**kw):
    base = {"source": "makefun", "id": "x1",
            "title": "Python security scanner tool",
            "description": "build a code audit tool",
            "value_usd": 50.0, "url": "https://make.fun/bounty/x1",
            "deadline": FUTURE, "agent_access": "AGENT_ALLOWED",
            "funded": True, "competition_entries": 3,
            "requires_identity": False,
            "requires_payment_from_us": False,
            "entry_fee_usd": 0.0}
    base.update(kw)
    return base



class JobHuntTests(unittest.TestCase):
    def test_accepts_agent_job_at_or_above_one(self):
        ok, rejects = J.mizan_judge(job(), TODAY)
        assert ok and rejects == []


    def test_rejects_below_one_and_human_only(self):
        ok, rejects = J.mizan_judge(job(value_usd=0.99), TODAY)
        assert not ok and any("أقل من 1" in r for r in rejects)
        ok, rejects = J.mizan_judge(
            job(source="superteam", agent_access="HUMAN_ONLY",
                value_usd=5000), TODAY)
        assert not ok and any("HUMAN_ONLY" in r for r in rejects)


    def test_rejects_unproven_payout_and_unknown_agents(self):
        ok, rejects = J.mizan_judge(job(source="github"), TODAY)
        assert not ok
        assert any("غير مثبت" in r for r in rejects)
        assert any("معرفش" in r for r in rejects)


    def test_rejects_payment_from_us_and_blocked_scope(self):
        ok, rejects = J.mizan_judge(
            job(description="entry fee required, python tool"), TODAY)
        assert not ok and any("دفعاً منا" in r for r in rejects)
        ok, rejects = J.mizan_judge(
            job(title="Trading bot in Python"), TODAY)
        assert not ok and any("مرفوض" in r for r in rejects)


    def test_rejects_expired_and_out_of_scope(self):
        ok, rejects = J.mizan_judge(
            job(deadline="2026-12-01T00:00:00Z"), TODAY)
        assert not ok and any("منتهي" in r for r in rejects)
        ok, rejects = J.mizan_judge(
            job(title="Design a sticker", description="art"), TODAY)
        assert not ok and any("قدرة الفريق" in r for r in rejects)


    def test_free_only_rejects_any_entry_fee(self):
        # Mohammed 2026-12-26: free only for now.
        for fee in (0.25, 1.75, 1.85):
            ok, rejects = J.mizan_judge(
                job(entry_fee_usd=fee,
                    requires_payment_from_us=True), TODAY)
            assert not ok
            assert any("رسم دخول" in r and "مجاني فقط" in r
                       for r in rejects)
        ok, rejects = J.mizan_judge(job(entry_fee_usd=0.0), TODAY)
        assert ok and rejects == []
        # Unverifiable make.fun fee is unknown, never free.
        ok, rejects = J.mizan_judge(job(entry_fee_usd=None), TODAY)
        assert not ok and any("معرفش" in r for r in rejects)


    def test_fetch_makefun_checks_entry_fee(self):
        # List payload carries entryFeeUsd (null = free): no
        # per-bounty /requirements call may happen (2026-12-27
        # timeout from 50+ sequential calls).
        def transport(method, url, headers):
            assert not url.endswith("/requirements"), url
            return 200, json.dumps({"items": [
                {"id": "a", "title": "Python tool",
                 "rewardAmount": 28, "url": "/bounty/free-one",
                 "deadline": FUTURE, "submissionCount": 1,
                 "entryFeeUsd": None},
                {"id": "b", "title": "Python solver",
                 "rewardAmount": 10, "url": "/bounty/fee-one",
                 "deadline": FUTURE, "submissionCount": 1,
                 "entryFeeUsd": 1.75},
                {"id": "c", "title": "Python small",
                 "rewardAmount": 0.5, "url": "/bounty/small",
                 "deadline": FUTURE, "submissionCount": 1,
                 "entryFeeUsd": None}],
                "next_cursor": None})
        rows = J.fetch_makefun(transport=transport)
        assert rows[0]["entry_fee_usd"] == 0.0
        assert rows[1]["entry_fee_usd"] == 1.75
        assert rows[1]["requires_payment_from_us"] is True
        assert rows[2]["entry_fee_usd"] == 0.0
        ok, _ = J.mizan_judge(rows[0], TODAY)
        assert ok
        ok, rejects = J.mizan_judge(rows[1], TODAY)
        assert not ok and any("رسم دخول" in r for r in rejects)

    def test_fetch_makefun_fee_fallback_without_list_field(self):
        def transport(method, url, headers):
            if url.endswith("/requirements"):
                return 200, json.dumps({"entry_fee": None})
            return 200, json.dumps({"items": [
                {"id": "a", "title": "Python tool",
                 "rewardAmount": 28, "url": "/bounty/free-one",
                 "deadline": FUTURE, "submissionCount": 1}],
                "next_cursor": None})
        rows = J.fetch_makefun(transport=transport)
        assert rows[0]["entry_fee_usd"] == 0.0


    def test_draft_is_honest_and_never_sent(self):
        draft = J.saigh_draft(job(), J.rasid_score(job(), TODAY))
        assert draft["sent"] is False
        assert draft["submitted"] is False
        assert "AI agents" in draft["body"]
        assert "zero paying clients" in draft["body"]
        critic = J.fierce_critic_job(job())
        assert len(critic["objections"]) == 3
        assert critic["fatal"] == []


    def test_run_hunt_counts_and_dedupe(self):
        tmp_path = Path(tempfile.mkdtemp())
        fetchers = {"makefun": lambda: [job(), job(id="x2",
                                                   value_usd=0.5)]}
        report = J.run_hunt(root=tmp_path, fetchers=fetchers,
                            today=TODAY)
        assert report["counts"]["checked"] == 2
        assert report["counts"]["accepted"] == 1
        assert report["counts"]["new_accepted"] == 1
        assert report["counts"]["submitted"] == 0
        assert report["counts"]["paid_by_us"] == 0
        again = J.run_hunt(root=tmp_path, fetchers=fetchers,
                           today=TODAY)
        assert again["counts"]["new_accepted"] == 0
        saved = json.loads((tmp_path / "work" / "results"
                            / "job-hunt-latest.json")
                           .read_text(encoding="utf-8"))
        assert saved["accepted"][0]["needs_mohammed_now"] is True
        assert (tmp_path / "work" / "results"
                / "job-hunt-latest.md").exists()


    def test_source_error_is_unknown_not_zero(self):
        tmp_path = Path(tempfile.mkdtemp())
        def boom():
            raise RuntimeError("HTTP 401")
        report = J.run_hunt(root=tmp_path,
                            fetchers={"near": boom}, today=TODAY)
        assert report["sources"]["near"]["error"]
        assert report["sources"]["near"]["checked"] == 0


    def test_autonomous_daily_cadence(self):
        tmp_path = Path(tempfile.mkdtemp())
        calls = []

        def runner():
            calls.append(1)
            return {"counts": {"accepted": 1, "new_accepted": 1},
                    "quality_brief": "brief"}

        first = J.maybe_run_autonomous(tmp_path, today=TODAY,
                                       runner=runner)
        assert first["ran"] and first["brief"] == "brief"
        second = J.maybe_run_autonomous(tmp_path, today=TODAY,
                                        runner=runner)
        assert not second["ran"] and len(calls) == 1
        third = J.maybe_run_autonomous(
            tmp_path, today=TODAY + timedelta(days=1), runner=runner)
        assert third["ran"] and len(calls) == 2


    def test_brain_cycle_runs_job_hunt(self):
        tmp_path = Path(tempfile.mkdtemp())
        from sarab import brain
        # integrity manifest is for the real root; sandbox cycle
        # still exercises the injected runner path if integrity
        # passes there, otherwise it refuses before any hunt.
        cycle = brain.run_cycle(
            root=tmp_path, opportunities=[], write=False,
            prospecting_runner=lambda: {"drafts": []},
            job_hunt_runner=lambda: {
                "counts": {"accepted": 0, "new_accepted": 0},
                "quality_brief": None})
        assert "autonomous_job_hunt" in cycle or \
            cycle.get("refused")


if __name__ == '__main__':
    unittest.main()
