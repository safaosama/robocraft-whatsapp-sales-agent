"""WhatsApp webhook. Run:  uvicorn app:app --port 8000
The integrator plugs the agent in with:  app.set_customer_handler(fn)   # fn(sender, text)
"""
import hashlib, hmac
from fastapi import FastAPI, Request, Response, HTTPException, BackgroundTasks
import config, store, whatsapp, approval

app = FastAPI(title="WhatsApp Sales Agent")
store.init()

_customer_handler = lambda sender, text: print(f"[no agent connected] {sender}: {text}")


def set_customer_handler(fn):
    global _customer_handler
    _customer_handler = fn


@app.get("/webhook")
def verify(request: Request):
    q = request.query_params
    if q.get("hub.mode") == "subscribe" and q.get("hub.verify_token") == config.VERIFY_TOKEN:
        return Response(q.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(403, "bad verify token")


@app.post("/webhook")
async def receive(request: Request, background: BackgroundTasks):
    raw = await request.body()
    if config.APP_SECRET:
        sig = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(config.APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise HTTPException(403, "bad signature")
    data = await request.json()
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            for m in change.get("value", {}).get("messages", []):
                if store.first_time(m.get("id")):          # skip re-deliveries from Meta
                    background.add_task(_route, m)         # slow work (LLM, Sheets) runs AFTER we answer 200
    return {"status": "ok"}   # answer Meta immediately


def _route(m):
    sender = m.get("from", "")
    if sender == config.OWNER_PHONE:
        if m.get("type") == "interactive":
            approval.handle_owner_reply(sender, button_id=m["interactive"].get("button_reply", {}).get("id"))
        else:
            approval.handle_owner_reply(sender, text=m.get("text", {}).get("body"))
        return
    if m.get("type") == "interactive":      # buttons from non-owners are never decisions
        store.log("-", "-", sender, "ignored_not_owner",
                  m["interactive"].get("button_reply", {}).get("id", "")[:80])
        return
    if m.get("type") != "text":
        whatsapp.send_text(sender, "ممكن تكتبي طلبك نصاً؟")
        return
    _customer_handler(sender, m["text"]["body"])