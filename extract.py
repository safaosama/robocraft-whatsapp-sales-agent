import json
import os
import time
import warnings
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from openpyxl import load_workbook

warnings.filterwarnings("ignore")

load_dotenv()
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

# النموذج الأساسي، وبديل لو الأساسي مشغول (503) بآخر محاولة
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash")
WORKBOOK = Path(__file__).resolve().parent / "Database_FINAL.xlsx"


def load_catalog():
    """يقرأ المنتجات والألوان من ملف المخزون."""
    wb = load_workbook(WORKBOOK, read_only=True, data_only=True)

    def table(sheet, first_col):
        rows = list(wb[sheet].iter_rows(values_only=True))
        h = next(i for i, r in enumerate(rows) if r and r[0] == first_col)
        head = rows[h]
        return [
            dict(zip(head, r))
            for r in rows[h + 1:]
            if r and str(r[0]).startswith("PRD")
        ]

    products = [
        (p["Product_ID"], p["Product_Name"])
        for p in table("Product_Catalog", "Product_ID")
    ]
    colors = sorted({r["Color"] for r in table("Inventory", "Variant_SKU") if r["Color"]})
    wb.close()
    return products, colors


PRODUCTS, COLORS = load_catalog()
VALID_IDS = {pid for pid, _ in PRODUCTS}
NAME_TO_ID = {name: pid for pid, name in PRODUCTS}
ID_TO_NAME = {pid: name for pid, name in PRODUCTS}

SYSTEM_TEMPLATE = """You are the message-understanding module of a WhatsApp sales assistant for a Jordanian Arabic clothing boutique.
Read the customer's messages (Jordanian Arabic, often short and informal) and return ONLY a JSON object with this exact shape:
{
  "intent": "greeting | thanks | order | stock_question | delivery_question | price_question | browse_options | discount | exchange | complaint | order_status | off_topic | other",
  "items": [ {"product_id": ..., "product": ..., "color": ..., "size": ..., "quantity": ...} ],
  "requested_color": ...,
  "name": ..., "city": ..., "address": ..., "payment": "cash | cliq | null",
  "missing": [...]
}

Product catalogue (ID = name):
<<CATALOG>>

Allowed colours (the colours the boutique stocks): <<COLORS>>

Intents:
- greeting: hello, السلام عليكم, هلا, صباح الخير, with no shopping content.
- thanks: تسلم, يعطيكي العافية, شكراً.
- order: the customer wants to buy, or is giving order details or answering your question (product, colour, size, name, city, address, payment).
- stock_question: asks whether a specific item is available, e.g. "في عندكم العنابي M؟".
- delivery_question: asks about the delivery fee, time or areas.
- price_question: asks how much something costs, e.g. "بكم؟", "هاد بكم؟".
- browse_options: asks what is available or for the options, e.g. "شو عندكم؟", "ممكن الألوان؟", "شو المقاسات؟", or describes what they want without naming an item, e.g. "أنا عم بدور على فستان للسهرة" or "بدي شي مريح للصيف".
- discount: asks for a discount or a lower price, e.g. "في خصم؟", "نزلي السعر".
- exchange: wants to exchange or return something already bought.
- complaint: the item received is wrong, damaged or late, or there is a problem with an order.
- order_status: asks about an existing or pending order, or how to confirm an order, e.g. "كيف أأكد الطلب؟", "وين طلبي؟".
- off_topic: anything unrelated to the boutique: weather, news, jokes, homework, other shops, personal questions to the assistant.
- other: related to the boutique but none of the above, or too unclear to tell.

Rules:
- Use null for anything not mentioned. Do not guess.
- A message that is only a greeting is "greeting", even "السلام عليكم" or "هلا".
- "order" needs a clear wish to buy or order details. Questions and browsing are never "order".
- items: one object per distinct item (different product, colour or size = a different item). If the message names no product, items is [].
- If the customer clearly names a catalogue product (even loosely), set product_id to its ID and product to the exact catalogue name.
- If the customer only gives a type (e.g. "فستان") or the match is unclear between several products, set product_id to null and product to the word the customer used. Never pick one at random.
- color must be exactly one of the allowed colours (map spelling variants, e.g. سودا -> أسود). If the customer asks for a colour that is NOT in the allowed list (e.g. أحمر، أزرق، ذهبي، فضي), set color to null and write the colour word as the customer said it in requested_color. Otherwise requested_color is null.
- size: use S, M or L (map ميديوم -> M, لارج -> L, سمول -> S). If the customer states any other size, keep it as written. If none, use null.
- quantity is always a JSON number (1, 2, 3), never a string. If an order does not state a quantity, use 1.
- city is only the city name (e.g. إربد). address is the rest of the delivery address, without the city. Extract city whenever a city is mentioned, for ANY intent (e.g. "التوصيل لعمّان بكم؟" gives city "عمّان").
- payment: "cash" for كاش, "cliq" for CliQ / كليك.
- Short answers: when the previous assistant reply asked for a colour, size, name, city, address or payment, a short reply such as "S", "أسود", "كاش" or "رنا" answers that question.
- The input may start with the assistant's previous reply (for example "الرد السابق للوكيل: ..."). If the customer refers to an item without naming it (for example "وهاد بكم؟" or "في منه بالأخضر؟"), take the product, colour or size from that previous reply or from the conversation.
- The input may contain several customer messages from the same conversation, one per line. Combine them into ONE order. A later message that names or clarifies a product, colour, size, name, city, address or payment completes the same item. Never create a second item just because the product was repeated or clarified.
- missing: ONLY for intent "order". List which of these are still missing: product (when product_id is null), color, size, name, city, address, payment. For every other intent, missing must be [].
- intents "discount", "complaint" and "exchange" are NOT handled by you: only set the intent."""

CATALOG_TEXT = "\n".join(f"{pid} = {name}" for pid, name in PRODUCTS)
SYSTEM = SYSTEM_TEMPLATE.replace("<<CATALOG>>", CATALOG_TEXT).replace(
    "<<COLORS>>", "، ".join(COLORS)
)


def fix_result(result):
    """يطابق المنتج ويحسب الناقص بالكود، لأن النموذج مش دايماً ثابت."""
    items = result.get("items") or []
    for item in items:
        pid = item.get("product_id")
        if pid not in VALID_IDS:
            pid = NAME_TO_ID.get((item.get("product") or "").strip())
        if pid in VALID_IDS:
            item["product_id"] = pid
            item["product"] = ID_TO_NAME[pid]
        else:
            item["product_id"] = None

    # لون مش موجود بالمخزون (مثلاً أحمر): ما نعتبره لون، ونعرف إنه طلبته الزبونة
    req = (result.get("requested_color") or "").strip() or None
    if req in COLORS:
        req = None
    for item in items:
        color = item.get("color")
        if color and color not in COLORS:
            req = req or color
            item["color"] = None
    result["unavailable_color"] = req

    if result.get("intent") == "order":
        missing = []
        if not items or any(not i.get("product_id") for i in items):
            missing.append("product")
        if items and any(not i.get("color") for i in items):
            missing.append("color")
        if items and any(not i.get("size") for i in items):
            missing.append("size")
        for field in ("name", "city", "address", "payment"):
            if not result.get(field):
                missing.append(field)
        result["missing"] = missing
    else:
        result["missing"] = []
    return result


def extract(message, retries=3):
    """يحوّل رسالة الزبونة إلى dict. لو النموذج مشغول: يعيد المحاولة، وآخر محاولة على النموذج البديل."""
    models = [MODEL] * (retries - 1) + [FALLBACK_MODEL] if retries > 1 else [MODEL]
    for attempt in range(retries):
        try:
            response = client.models.generate_content(
                model=models[attempt],
                contents=message,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM,
                    response_mime_type="application/json",
                ),
            )
            return fix_result(json.loads(response.text))
        except Exception as e:
            if attempt == retries - 1:
                raise
            print(f"محاولة {attempt + 1} فشلت ({e}). بعيد المحاولة...")
            time.sleep(2 * (attempt + 1))

if __name__ == "__main__":
    print(f"تم تحميل {len(PRODUCTS)} منتج و{len(COLORS)} لون من الشيت.")
    while True:
        msg = input("اكتبي رسالة الزبونة (أو اضغطي Enter فاضي للخروج): ")
        if not msg.strip():
            break
        print(json.dumps(extract(msg), ensure_ascii=False, indent=2)) 
