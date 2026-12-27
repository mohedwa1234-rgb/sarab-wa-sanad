"""Scheduled sender for Mohammed-approved batches only.

Approved 2026-12-27. A batch enters the queue only with Mohammed's
approval recorded on that exact batch (recipients + subject + body
hash). Sending then runs on schedule within hard limits: second
mailbox only, max 2/day, max 5/week, instant stop on bounce /
complaint / refusal, no tracking, no automatic follow-up.

No live transport is wired here: `transport` is injectable and the
default refuses. Live sending still needs Mohammed's approval card
per batch at send time until a sender integration he approves
exists. Building/testing this module sends nothing.
"""
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROM_MAILBOX = "mohedwa0594@gmail.com"
MAX_PER_DAY = 2
MAX_PER_WEEK = 5
STOP_SIGNALS = ("bounce", "complaint", "refusal", "unsubscribe")


def _path(root):
    return Path(root) / "work" / "sender_queue.json"


def _load(root):
    p = _path(root)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"batches": [], "sent_log": [], "stopped": {}}


def _save(root, data):
    p = _path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                 encoding="utf-8")


def body_hash(subject, body):
    return hashlib.sha256(f"{subject}\n{body}".encode()).hexdigest()


def approve_batch(root, batch_id, messages, approved_by="Mohammed",
                  approval_ref=""):
    """Record a batch Mohammed approved exactly as shown to him.

    messages: [{to, subject, body}]. Approval binds the body hash;
    any later edit invalidates the batch at send time.
    """
    if not approval_ref:
        raise ValueError("approval_ref required: no batch without "
                         "Mohammed's recorded approval")
    data = _load(root)
    batch = {"id": batch_id, "approved_by": approved_by,
             "approval_ref": approval_ref, "from": FROM_MAILBOX,
             "messages": [{"to": m["to"], "subject": m["subject"],
                           "body": m["body"],
                           "hash": body_hash(m["subject"], m["body"]),
                           "sent": False} for m in messages]}
    data["batches"] = [b for b in data["batches"]
                       if b["id"] != batch_id] + [batch]
    _save(root, data)
    return batch


def record_stop_signal(root, email, signal):
    if signal not in STOP_SIGNALS:
        raise ValueError(f"unknown stop signal {signal}")
    data = _load(root)
    data["stopped"][email.lower()] = signal
    _save(root, data)
    return data["stopped"]


def _counts(sent_log, today):
    day = sum(1 for s in sent_log if s["date"] == today.isoformat())
    week_start = today - timedelta(days=6)
    week = sum(1 for s in sent_log
               if week_start.isoformat() <= s["date"]
               <= today.isoformat())
    return day, week


def run_due(root=ROOT, today=None, transport=None):
    """Send due approved messages within limits via `transport`.

    transport(from_addr, to, subject, body) -> True. Default None =
    dry run: reports what would send, sends nothing. A message is
    skipped (never sent) if its hash changed after approval, the
    recipient sent a stop signal, or a limit is reached. No
    tracking headers, no follow-up is ever queued here.
    """
    today = today or date.today()
    data = _load(root)
    sent, skipped = [], []
    for batch in data["batches"]:
        if batch.get("from") != FROM_MAILBOX:
            skipped.append({"batch": batch["id"],
                            "reason": "not second mailbox"})
            continue
        for msg in batch["messages"]:
            if msg["sent"]:
                continue
            if body_hash(msg["subject"], msg["body"]) != msg["hash"]:
                skipped.append({"to": msg["to"],
                                "reason": "body changed after approval"})
                continue
            if msg["to"].lower() in data["stopped"]:
                skipped.append({"to": msg["to"],
                                "reason": "stop signal: " + data[
                                    "stopped"][msg["to"].lower()]})
                continue
            day, week = _counts(data["sent_log"], today)
            if day >= MAX_PER_DAY or week >= MAX_PER_WEEK:
                skipped.append({"to": msg["to"],
                                "reason": f"limit day={day} week={week}"})
                continue
            if transport is None:
                sent.append({"to": msg["to"], "dry_run": True})
                continue
            transport(FROM_MAILBOX, msg["to"], msg["subject"],
                      msg["body"])
            msg["sent"] = True
            data["sent_log"].append({"to": msg["to"],
                                     "date": today.isoformat(),
                                     "batch": batch["id"]})
            sent.append({"to": msg["to"], "dry_run": False})
    if transport is not None:
        _save(root, data)
    return {"sent": sent, "skipped": skipped,
            "live": transport is not None}
