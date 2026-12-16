"""Thin WhatsApp Cloud API client. In MOCK mode nothing leaves the machine."""
import os
import requests
import config

OUTBOX = []  # filled in mock mode; used by simulate.py and tests

BASE = f"https://graph.facebook.com/{config.API_VERSION}/{config.PHONE_NUMBER_ID}"
HEADERS = {"Authorization": f"Bearer {config.TOKEN}"}


def _post(payload):
    if config.MOCK_MODE:
        OUTBOX.append(payload)
        print(f"[MOCK WhatsApp -> {payload.get('to')}] {payload.get('type')}: "
              f"{_preview(payload)}")
        return {"mock": True}
    r = requests.post(f"{BASE}/messages", json=payload, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.json()


def _preview(p):
    t = p["type"]
    if t == "text":
        return p["text"]["body"]
    if t == "interactive":
        return p["interactive"]["body"]["text"].replace("\n", " | ")
    if t == "document":
        return p["document"].get("filename", "")
    return ""


def send_text(to, body):
    return _post({"messaging_product": "whatsapp", "to": to, "type": "text",
                  "text": {"body": body}})


def upload_pdf(path):
    """Upload a PDF to WhatsApp and return its media id."""
    if config.MOCK_MODE:
        return f"mock-media-{path}"
    with open(path, "rb") as f:
        r = requests.post(
            f"{BASE}/media", headers=HEADERS,
            data={"messaging_product": "whatsapp", "type": "application/pdf"},
            files={"file": (os.path.basename(path), f, "application/pdf")}, timeout=30)
    r.raise_for_status()
    return r.json()["id"]


def send_pdf(to, path, filename, caption=""):
    media_id = upload_pdf(path)
    return _post({"messaging_product": "whatsapp", "to": to, "type": "document",
                  "document": {"id": media_id, "filename": filename, "caption": caption}})


def send_buttons(to, body, buttons):
    """buttons: list of (id, title). Max 3 buttons, title max 20 chars."""
    return _post({
        "messaging_product": "whatsapp", "to": to, "type": "interactive",
        "interactive": {
            "type": "button", "body": {"text": body},
            "action": {"buttons": [{"type": "reply", "reply": {"id": i, "title": t[:20]}}
                                   for i, t in buttons[:3]]}}}) 