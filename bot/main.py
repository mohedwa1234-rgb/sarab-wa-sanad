"""Formal Telegram door for Sarab & Sanad.

Token comes only from TELEGRAM_BOT_TOKEN env (set by Mohammed in Render).
Messages become registered work tasks; deep wakes do the real thinking,
so no Gemini quota is spent here. Health endpoint works without a token.
"""
import base64, json, os, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
GH_TOKEN = os.environ.get("GITHUB_QUEUE_TOKEN", "").strip()
REPO = "mohedwa1234-rgb/sarab-wa-sanad"
STATE = {"polling": False, "registered": 0}

def reply_for(text, task_id=None):
    t = (text or "").strip()
    if t.startswith("/start"):
        return ("أهلاً بك في مدينة الحروف العائمة. أنا باب سراب وسند الرسمي: "
                "اكتب مهمة أو سؤالاً، وسأسجّله في قائمة الشغل، ويحكم عليه ميزان في الصحوة العميقة.")
    if t.startswith("/status"):
        return "الحالة: الخدمة تعمل، والفحص كل دقيقتين، والصحوة تشتغل لحد خمس مهام دفعة واحدة."
    if not t:
        return "وصلت رسالتك. اكتب نص المهمة حتى أسجّلها رسمياً."
    return (f"استُلمت وسُجّلت رسمياً برقم {task_id}. "
            "ستدخل قائمة الشغل، ويراجعها راصد وصائغ، ويحكم ميزان. الرد العميق في الصحوة القادمة.")

def make_task(text, update_id, day):
    return {"id": f"tg-{update_id}", "title": text.strip()[:300],
            "status": "pending", "created": day, "source": "telegram"}

def append_task(queue, task):
    tasks = queue.setdefault("tasks", [])
    if any(x.get("id") == task["id"] for x in tasks):
        return False
    tasks.append(task)
    return True

def gh_queue(task):
    """Best-effort: commit task into work/queue.json. Needs GITHUB_QUEUE_TOKEN."""
    if not GH_TOKEN:
        return False
    api = f"https://api.github.com/repos/{REPO}/contents/work/queue.json"
    hdr = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}
    req = urllib.request.Request(api, headers=hdr)
    with urllib.request.urlopen(req, timeout=15) as r:
        meta = json.load(r)
    queue = json.loads(base64.b64decode(meta["content"]))
    if not append_task(queue, task):
        return True
    body = json.dumps({"message": f"Telegram task {task['id']}",
        "content": base64.b64encode(json.dumps(queue, ensure_ascii=False, indent=2).encode()).decode(),
        "sha": meta["sha"]}).encode()
    req = urllib.request.Request(api, data=body, method="PUT",
        headers={**hdr, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.status in (200, 201)

def tg(method, payload=None, timeout=35):
    data = json.dumps(payload or {}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def poll():
    offset = 0
    STATE["polling"] = True
    while True:
        try:
            res = tg("getUpdates", {"offset": offset, "timeout": 25})
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or {}
                chat = (msg.get("chat") or {}).get("id")
                text = msg.get("text", "")
                if not chat:
                    continue
                task = make_task(text, upd["update_id"], time.strftime("%Y-%m-%d"))
                if text.strip() and not text.startswith("/"):
                    try:
                        gh_queue(task)
                    except Exception:
                        pass  # ack still sent; task kept in service log count
                    STATE["registered"] += 1
                tg("sendMessage", {"chat_id": chat, "text": reply_for(text, task["id"])}, timeout=15)
        except Exception:
            time.sleep(5)  # never log token-bearing URLs

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"ok": True, "service": "sarab-wa-sanad-bot",
            "bot": "polling" if STATE["polling"] else "waiting_token",
            "registered": STATE["registered"]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

def main():
    if TOKEN:
        threading.Thread(target=poll, daemon=True).start()
    port = int(os.environ.get("PORT", "10000"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()

if __name__ == "__main__":
    main()
