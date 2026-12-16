"""يربط الوكيل بالمخزون (Google Sheets) والفاتورة والموافقة وواتساب.

التشغيل:  uvicorn bot:app --port 8000
"""
import threading
import uuid
from collections import defaultdict
from datetime import datetime

import app as wa                      # الـwebhook (شغل صفا)
import approval
import config
import whatsapp
import agent
import stock
from invoice import make_invoice      # الفاتورة (شغل جنى)

app = wa.app
_threads = []
_locks = defaultdict(threading.Lock)  # رسالة واحدة بالوقت لكل زبونة


def _say(sender, text):
    agent.remember_reply(sender, text)
    whatsapp.send_text(sender, text)


def _new_order_id():
    return f"ORD-{datetime.now():%m%d-%H%M%S}-{uuid.uuid4().hex[:3]}"


# ------------------------------------------------------------ طلب كامل
def _unavailable_text(problems):
    lines = []
    for it in problems:
        alts = stock.alternatives(it["product_id"], it["size"], it["quantity"], it["color"])
        base = f"للأسف {it['product']} لون {it['color']} مقاس {it['size']} غير متوفر"
        if alts:
            lines.append(base + ". المتوفر بنفس المقاس: " + "، ".join(a["color"] for a in alts) + ".")
        else:
            lines.append(base + " حالياً.")
    lines.append("بدك تختاري شي ثاني؟")
    return "\n".join(lines)


def _process_order(sender, data):
    items, problems = [], []
    for it in data["items"]:
        qty = int(it.get("quantity") or 1)
        s = stock.check_stock(it["product_id"], it["color"], it["size"], qty)
        line = {"product_id": it["product_id"], "product": it["product"],
                "color": it["color"], "size": it["size"], "quantity": qty,
                "sku": s["sku"], "unit_price": s["unit_price"]}
        items.append(line)
        if not s["in_stock"]:
            problems.append(line)

    if problems:
        _say(sender, _unavailable_text(problems))
        return

    fee = stock.delivery_fee()
    order = {
        "id": _new_order_id(),
        "name": data["name"],
        "city": data["city"],
        "address": f"{data['city']} - {data['address']}",
        "payment": data["payment"],
        "order_date": datetime.now().strftime("%Y-%m-%d"),
        "delivery_fee": fee,
        "items": items,
    }
    total = sum(i["unit_price"] * i["quantity"] for i in items) + fee

    draft_pdf = make_invoice(order, draft=True, delivery_fee=fee)
    stock.record_pending_order(order, sender, draft_pdf)          # Google Sheets
    approval.submit_for_approval(order, sender, draft_pdf, total)  # واتساب لصاحبة المحل
    whatsapp.send_text(sender, "تمام! جهّزت طلبك وأرسلته لصاحبة المحل للتأكيد، وبترد عليكِ بأقرب وقت.")
    agent.reset_session(sender)


# ------------------------------------------------------------ أسئلة
def _answer_question(sender, data, text):
    intent = data.get("intent")
    items = data.get("items") or []
    it = items[0] if items else None

    if intent == "delivery_question":
        _say(sender, f"رسوم التوصيل {stock.delivery_fee():g} دنانير.")
    elif intent == "stock_question":
        if data.get("unavailable_color"):
            _say(sender, agent.unavailable_color_reply(data))
        elif not it or not it.get("product_id"):
            _say(sender, agent.product_question(items))
        elif not it.get("color"):
            _say(sender, agent.question_for(data, "color"))
        elif not it.get("size"):
            _say(sender, agent.question_for(data, "size"))
        else:
            s = stock.check_stock(it["product_id"], it["color"], it["size"], 1)
            if s["in_stock"]:
                _say(sender, f"{it['product']} لون {it['color']} مقاس {it['size']} متوفر، "
                             f"سعره {s['unit_price']:g} دينار.")
            else:
                _say(sender, _unavailable_text([{**it, "quantity": 1}]))
    elif intent == "price_question":
        # السعر: القرار لصاحبة المحل. الطلب بيضل محفوظ عشان ما نعيد الأسئلة بعدين
        approval.escalate_to_owner(sender, text, intent)
    else:   # أي شي ثاني ما إله رد جاهز
        _say(sender, agent.REPLIES["other"])


# ------------------------------------------------------------ مسار الرسالة
def _handle(sender, text):
    with _locks[sender]:
        try:
            result = agent.handle_message(text, sender)
            action, data = result["action"], result["data"]
            if action == "escalate_to_owner":
                approval.escalate_to_owner(sender, text, data.get("intent"))
            elif action in ("ask_customer", "reply"):
                _say(sender, result["reply"])
            elif action == "ready_for_stock_check":
                _process_order(sender, data)
            else:
                _answer_question(sender, data, text)
        except Exception as e:                      # لا ننهار قدام الزبونة
            print(f"[خطأ] {type(e).__name__}: {e}")
            # ما نطلب من الزبونة تعيد رسالتها: رسالتها محفوظة، وصاحبة المحل تنعلم
            try:
                whatsapp.send_text(sender, "معلش، في تأخير بسيط عندنا. وصلتني رسالتك وبرد عليكِ بأقرب وقت 🙏")
                whatsapp.send_text(config.OWNER_PHONE,
                                   f"⚠️ الوكيل ما قدر يرد على {sender}\nالسبب: {type(e).__name__}\nآخر رسالة: {text}")
            except Exception as notify_error:
                print(f"[خطأ بالإشعار] {notify_error}")


def customer_handler(sender, text):
    """الـwebhook ينادي هاد، والشغل الفعلي بخيط منفصل عشان Meta ما يعيد الإرسال."""
    t = threading.Thread(target=_handle, args=(sender, text), daemon=True)
    _threads.append(t)
    t.start()


def wait_idle():
    for t in list(_threads):
        t.join()


# ------------------------------------------------------------ بعد قرار صاحبة المحل
def on_approved(order):
    try:
        pdf = make_invoice(order, draft=False, delivery_fee=order.get("delivery_fee"))
        ok, why = stock.deduct_stock(order)          # يعيد فحص الكمية، ويخصم مرة وحدة
        if not ok:
            return False, why
        stock.record_final_invoice(order, pdf)
        return True, pdf
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def on_rejected(order):
    stock.record_rejection(order)


wa.set_customer_handler(customer_handler)
approval.set_handlers(on_approved=on_approved, on_rejected=on_rejected)