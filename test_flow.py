import os
import tempfile
import warnings

warnings.filterwarnings("ignore")
os.environ.setdefault("OWNER_PHONE", "962790000000")
os.environ["WHATSAPP_TOKEN"] = ""        # واتساب بالمحاكاة بس. Gemini والشيت حقيقيين
os.environ["WHATSAPP_APP_SECRET"] = ""
os.environ["AGENT_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient

import bot
import config
import stock
import whatsapp

client = TestClient(bot.app)
CUSTOMER = "962791111111"


def post(message):
    body = {"entry": [{"changes": [{"value": {"messages": [message]}}]}]}
    client.post("/webhook", json=body)


def customer(text):
    print(f"\n>>> الزبونة: {text}")
    post({"from": CUSTOMER, "type": "text", "text": {"body": text}})
    bot.wait_idle()


def owner_click(index):
    btn = [p for p in whatsapp.OUTBOX if p["type"] == "interactive"][-1]
    button_id = btn["interactive"]["action"]["buttons"][index]["reply"]["id"]
    print(f"\n>>> صاحبة المحل تضغط: {'موافقة' if index == 0 else 'رفض'}")
    post({"from": config.OWNER_PHONE, "type": "interactive",
          "interactive": {"button_reply": {"id": button_id}}})


qty = lambda: stock.check_stock("PRD012", "عنابي", "M", 1)["available_qty"]

print("المخزون قبل:", qty())
customer("بدي عباية مطرزة عنابي مقاس M")
customer("اسمي رنا، من إربد، حي الحصن، الدفع كاش")
print("المخزون وهو بانتظار الموافقة:", qty())
owner_click(0)
print("\nالمخزون بعد الموافقة:", qty())