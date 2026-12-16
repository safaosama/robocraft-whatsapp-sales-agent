"""يفهم رسائل الزبونة ويقرر الرد. يحفظ حالة الطلب لكل زبونة، ويكمل من وين وقفنا بدون ما يعيد نفس السؤال."""
import re

import stock
from extract import COLORS, PRODUCTS, extract, fix_result

ESCALATE = {"exchange", "complaint", "discount"}      # تحويل لصاحبة المحل وإعادة الطلب من أول
ESCALATE_KEEP_ORDER = {"order_status"}                # تحويل بدون ما يمسح الطلب الجاري
CHAT = {"greeting", "thanks", "off_topic", "other"}   # ردود جاهزة، بدون تحويل
SHOP = {"stock_question", "delivery_question", "price_question"}  # يجاوبها bot.py
KNOWN = ESCALATE | ESCALATE_KEEP_ORDER | CHAT | SHOP | {"order", "browse_options"}

# فحص بسيط بالكود، لأن النموذج أحياناً يصنّف الشكر والسلام غلط
THANKS_RE = re.compile(r"(شكر|تسلم|يعطيك|يعافيك|مشكور|ممنون)")
GREET_RE = re.compile(r"^\s*(السلام|سلام|مرحبا|مرحبتين|هلا|هلو|اهلا|أهلا|صباح|مساء)")
ORDER_FIELDS = ("name", "city", "address", "payment")
MAX_LINES = 10

QUESTIONS = {
    "color": "أي لون بتفضلي؟",
    "size": "أي مقاس بتحبي؟ (S / M / L)",
    "name": "ممكن اسمك؟",
    "city": "من أي مدينة؟",
    "address": "شو عنوان التوصيل بالتفصيل؟",
    "payment": "كيف بدك تدفعي: كاش ولا CliQ؟",
}

REPLIES = {
    "greeting": "وعليكم السلام ورحمة الله، أهلين فيكِ! كيف فيني ساعدك؟",
    "thanks": "الله يعافيكِ! إذا بدك شي ثاني أنا هون 🌸",
    "off_topic": "معلش، أنا بساعد بس بالفساتين والعبايات والأطقم، والمقاسات والألوان والتوصيل وتسجيل الطلب 🙏 شو بتحبي تعرفي؟",
    "other": "تمام، احكيلي شو بتدوري عليه (مثلاً: فستان سهرة، عباية يومية، طقم بيجاما) وبوريكِ المتوفر 🌸",
}
CATEGORY_MENU = "عندنا فساتين، عبايات، ترنج، وأطقم. شو بتدوري عليه؟"

SIZE_WORDS = {"s": "S", "m": "M", "l": "L", "سمول": "S", "ميديوم": "M", "لارج": "L"}
PAY_WORDS = {"كاش": "cash", "cash": "cash", "cliq": "cliq", "كليك": "cliq",
             "كليق": "cliq", "سليك": "cliq", "سيليك": "cliq"}
NOT_A_NAME = {"تمام", "ماشي", "اوكي", "أوكي", "ok", "لا", "نعم", "شكرا", "شكراً", "هلا"}

# ذاكرة المحادثات: لكل زبونة سجل الرسائل + حالة الطلب الحالي + آخر سؤال طرحناه (المفتاح = رقم المرسل)
SESSIONS = {}


def _state(sender_id):
    return SESSIONS.setdefault(sender_id, {"lines": [], "order": {}, "asked": None})


def reset_session(sender_id):
    SESSIONS.pop(sender_id, None)


def remember_reply(sender_id, reply):
    """يحفظ رد الوكيل بالذاكرة، عشان ردود زي "وهاد بكم؟" تنفهم بسياقها."""
    _state(sender_id)["lines"].append(f"الرد السابق للوكيل: {reply}")


def _first_item(data):
    items = data.get("items") or []
    return items[0] if items else {}


def product_question(items):
    """يسأل أي منتج بالضبط، ويعرض الخيارات من الكتالوج."""
    word = next((i.get("product") for i in items if not i.get("product_id")), None)
    options = [name for _, name in PRODUCTS if word and word in name]
    if options:
        return "أي واحد بتقصدي؟\n" + "\n".join(f"- {o}" for o in options)
    return "أي منتج بالضبط بتقصدي؟"


def _colors_text(product_id, name):
    """الألوان المتوفرة فعلاً (من المخزون) لمنتج معيّن."""
    try:
        colors = stock.colors_for(product_id)
    except Exception as e:   # لو الشيت ما انقرأ، نعرض ألوان الكتالوج بدل ما نقول "ما في"
        print(f"[تحذير] ما قدرت أقرأ المخزون: {e}")
        colors = COLORS
    if not colors:
        return f"للأسف ما في ألوان متوفرة من {name} حالياً."
    return f"ألوان {name} المتوفرة: " + "، ".join(colors)


def question_for(data, field):
    """السؤال المناسب للحقل الناقص، ومعه الخيارات المتوفرة لو بنعرفها."""
    if field == "product":
        return product_question(data.get("items") or [])
    if field == "color":
        it = _first_item(data)
        if it.get("product_id"):
            return "أي لون بتفضلي؟\n" + _colors_text(it["product_id"], it["product"])
    return QUESTIONS.get(field, "ممكن توضحي أكتر؟")


def unavailable_color_reply(data):
    """الزبونة طلبت لون ما عنده مخزون (مثلاً أحمر): نقولها بصراحة ونعرض البديل."""
    it = _first_item(data)
    if it.get("product_id"):
        tail = _colors_text(it["product_id"], it["product"])
    else:
        tail = "الألوان المتوفرة عندنا: " + "، ".join(COLORS)
    return f"للأسف اللون {data['unavailable_color']} مش متوفر حالياً.\n{tail}\nشو بتفضلي؟"


def _browse_reply(data):
    """الزبونة بتسأل شو عندكم: نعرض الألوان أو المنتجات أو التصنيفات."""
    it = _first_item(data)
    if it.get("product_id"):
        return _colors_text(it["product_id"], it["product"]) + "\nأي لون بتفضلي؟"
    if data.get("items"):
        return product_question(data["items"])
    return CATEGORY_MENU


def _merge(prev, new):
    """يحافظ على اللي قالته الزبونة قبل، لو النموذج ما ذكره بهالرسالة. هيك ما نرجع نسأل نفس السؤال."""
    merged = dict(new)
    for field in ORDER_FIELDS:
        if not merged.get(field) and prev.get(field):
            merged[field] = prev[field]

    old_items = prev.get("items") or []
    items = []
    for item in merged.get("items") or []:
        item = dict(item)
        old = next((o for o in old_items
                    if o.get("product_id") and o.get("product_id") == item.get("product_id")), None)
        if old:
            for field in ("color", "size"):
                if not item.get(field) and old.get(field):
                    item[field] = old[field]
        items.append(item)
    # رسالة بدون منتج محدد ("S" مثلاً) ما تمسح المنتج اللي اختارته قبل
    if old_items and any(o.get("product_id") for o in old_items) and not any(i.get("product_id") for i in items):
        items = old_items
    merged["items"] = items
    return merged


def _fill_short_answer(data, asked, text):
    """جواب قصير على آخر سؤال طرحناه ("S"، "كاش"، "رنا") ينحفظ حتى لو النموذج ما التقطه."""
    answer = text.strip().strip(".!؟?،, ")
    if not answer or len(answer.split()) > 3 or answer in NOT_A_NAME:
        return
    it = _first_item(data)
    if asked == "color" and answer in COLORS and it and not it.get("color"):
        it["color"] = answer
    elif asked == "size" and it and not it.get("size") and SIZE_WORDS.get(answer.lower()):
        it["size"] = SIZE_WORDS[answer.lower()]
    elif asked == "payment" and not data.get("payment"):
        data["payment"] = PAY_WORDS.get(answer.lower())
    elif asked in ("name", "city") and not data.get(asked):
        data[asked] = answer


def _pending(data):
    """الناقص من الطلب (حتى لو الرسالة الحالية مش طلب)، عشان نكمل بعد سؤال جانبي."""
    return fix_result({**data, "intent": "order"}).get("missing") or []


def handle_message(text, sender_id="local"):
    st = _state(sender_id)
    # الرسالة تنحفظ قبل الفهم، فلو صار خلل ما بنحتاج الزبونة تعيد إرسالها
    st["lines"].append(text)

    data = extract("\n".join(st["lines"][-MAX_LINES:]))  # الوكيل يقرأ المحادثة، مش آخر رسالة بس
    intent = data.get("intent") if data.get("intent") in KNOWN else "other"
    if intent in ("off_topic", "other") and len(text.split()) <= 6:
        if THANKS_RE.search(text):
            intent = "thanks"
        elif GREET_RE.search(text):
            intent = "greeting"
    data = _merge(st["order"], data)
    _fill_short_answer(data, st["asked"], text)
    data = fix_result(data)
    data["intent"] = intent
    st["order"] = data
    st["asked"] = None

    if intent in ESCALATE:
        reset_session(sender_id)
        return {"action": "escalate_to_owner", "reply": "", "data": data}
    if intent in ESCALATE_KEEP_ORDER:
        st["order"] = data          # الطلب الجاري يضل محفوظ
        return {"action": "escalate_to_owner", "reply": "", "data": data}

    pending = _pending(data)
    in_progress = bool(data.get("items") or any(data.get(f) for f in ORDER_FIELDS))

    if intent == "order":
        if data.get("unavailable_color") and not _first_item(data).get("color"):
            st["asked"] = "color"
            return {"action": "ask_customer", "reply": unavailable_color_reply(data), "data": data}
        if pending:
            st["asked"] = pending[0]
            return {"action": "ask_customer", "reply": question_for(data, pending[0]), "data": data}
        # الطلب كامل: bot.py يفحص المخزون وهو اللي ينهي الجلسة
        return {"action": "ready_for_stock_check", "reply": "", "data": data}

    if intent == "browse_options":
        return {"action": "reply", "reply": _browse_reply(data), "data": data}

    if intent in CHAT:
        reply = REPLIES[intent]
        if pending and in_progress:   # بنرجع للطلب بعد الرد الجانبي، بدون ما نبدأ من الصفر
            st["asked"] = pending[0]
            reply += "\n\n" + question_for(data, pending[0])
        return {"action": "reply", "reply": reply, "data": data}

    # أسئلة المخزون والتوصيل والسعر: bot.py يجاوبها
    return {"action": "other_question", "reply": "", "data": data}


if __name__ == "__main__":
    # تجربة الفهم لحالها (بدون واتساب ولا مخزون)
    while True:
        msg = input("رسالة الزبونة (Enter فاضي للخروج): ")
        if not msg.strip():
            break
        result = handle_message(msg)
        print("الإجراء:", result["action"])
        if result["action"] == "other_question":
            print("الرد: (سؤال مخزون/توصيل/سعر: bot.py هو اللي يجاوب عليه بالشيت)")
        else:
            print("الرد:", result["reply"])
        print()
