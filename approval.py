"""Owner-approval flow (WhatsApp). Knows nothing about invoices, stock or the LLM.

The integrator (agent) calls:
    submit_for_approval(order, customer_phone, draft_pdf_path, total)
    escalate_to_owner(customer_phone, text, intent)
and registers what happens after the owner's decision:
    set_handlers(on_approved=fn, on_rejected=fn)
      on_approved(order) -> (True, final_pdf_path)  or  (False, "reason")   # re-check stock, deduct once, make final invoice
      on_rejected(order) -> None
"""
import json
import config, store, whatsapp

APPROVE, REJECT = "approve", "reject"
ESCALATE_INTENTS = {"exchange", "complaint", "discount"}   # decided by the owner, never the agent
PAY_AR = {"cash": "كاش", "cliq": "CliQ"}

_on_approved = lambda order: (False, "on_approved handler not registered")
_on_rejected = lambda order: None


def set_handlers(on_approved=None, on_rejected=None):
    global _on_approved, _on_rejected
    if on_approved: _on_approved = on_approved
    if on_rejected: _on_rejected = on_rejected


def escalate_to_owner(customer_phone, text, intent):
    whatsapp.send_text(config.OWNER_PHONE,
                       f"رسالة تحتاج قرارك ({intent})\nمن الزبونة: {customer_phone}\n\n{text}")
    store.log("-", "-", "agent", "escalated_to_owner", f"{intent} from {customer_phone}")
    whatsapp.send_text(customer_phone, "حوّلنا رسالتك لصاحبة المحل وبترد عليكِ بأقرب وقت.")


def _items_text(order):
    return "\n".join(f"- {i['product']} / {i['color']} / {i['size']} × {i['quantity']}"
                     for i in order["items"])


def submit_for_approval(order, customer_phone, draft_pdf_path, total):
    """order needs: id, name, address, payment, items[{product,color,size,quantity}]."""
    version = store.add_pending(order, customer_phone)
    pay = PAY_AR.get(order.get("payment"), order.get("payment"))
    summary = (f"طلب جديد بانتظار قرارك\n"
               f"رقم الطلب: {order['id']} (نسخة {version})\n"
               f"الزبونة: {order['name']} - رقم: {customer_phone}\n"
               f"العنوان: {order['address']}\n"
               f"{_items_text(order)}\n"
               f"المجموع مع التوصيل: {float(total):.2f} دينار\n"
               f"الدفع: {pay}")
    whatsapp.send_pdf(config.OWNER_PHONE, draft_pdf_path, f"DRAFT_{order['id']}.pdf", "مسودة الفاتورة")
    whatsapp.send_buttons(config.OWNER_PHONE, summary, [
        (f"{APPROVE}|{order['id']}|{version}", "موافقة"),
        (f"{REJECT}|{order['id']}|{version}", "رفض")])
    store.log(order["id"], version, "agent", "sent_for_approval")
    return version


def handle_owner_reply(sender, button_id=None, text=None):
    """Only a button tied to a specific order id AND version counts as a decision."""
    if sender != config.OWNER_PHONE:
        store.log("-", "-", sender, "ignored_not_owner", (button_id or text or "")[:80])
        return "ignored"
    if not button_id or button_id.count("|") != 2:
        whatsapp.send_text(sender, "لتأكيد أو رفض طلب، استخدمي زر (موافقة / رفض) تحت ملخص الطلب.")
        return "not_a_decision"

    action, order_id, version = button_id.split("|")
    row = store.get(order_id, version)
    if action not in (APPROVE, REJECT) or not row:
        whatsapp.send_text(sender, "هذا الطلب غير موجود أو تغيّر. استخدمي آخر ملخص أُرسل لكِ.")
        return "unknown"
    if row["status"] != "pending":
        whatsapp.send_text(sender, f"الطلب {order_id} تمت معالجته مسبقاً ({row['status']}).")
        store.log(order_id, version, sender, "duplicate_click", action)
        return "duplicate"

    order = json.loads(row["order_json"])
    if action == REJECT:
        if store.decide(order_id, version, "rejected"):
            store.log(order_id, version, "owner", "rejected")
            _on_rejected(order)
            whatsapp.send_text(sender, f"تم رفض الطلب {order_id}. لم يتم أي إجراء.")
        return "rejected"

    if not store.decide(order_id, version, "approved"):   # first click wins
        return "duplicate"
    store.log(order_id, version, "owner", "approved")

    ok, result = _on_approved(order)
    if not ok:
        store.log(order_id, version, "system", "execution_failed", str(result))
        whatsapp.send_text(sender, f"وافقتِ على {order_id} لكن لم ينفّذ: {result}")
        return "approved_but_failed"
    whatsapp.send_pdf(row["customer_phone"], result, f"INVOICE_{order_id}.pdf",
                      "تم تأكيد طلبك، هاي فاتورتك. شكراً لثقتك!")
    store.log(order_id, version, "system", "final_invoice_sent")
    whatsapp.send_text(sender, f"تم تأكيد الطلب {order_id} وإرسال الفاتورة النهائية للزبونة.")
    return "approved"
