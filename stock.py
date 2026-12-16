"""طبقة Google Sheets الحقيقية: فحص المخزون، تسجيل الطلب، الخصم بعد الموافقة، والسجلات.

الاتصال عبر gspread وحساب خدمة (credentials.json). لا بيانات وهمية هنا:
كل قراءة وكتابة تذهب إلى الشيت الحقيقي المحدد برقمه في .env (GOOGLE_SHEET_ID).
"""
import hashlib
import os
import threading
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

CREDENTIALS = BASE_DIR / "credentials.json"
LOCK = threading.Lock()   # يمنع تنفيذين متزامنين داخل نفس العملية
INPUT = "USER_ENTERED"
_book = None


# ---------------------------------------------------------------- أدوات داخلية
def _spreadsheet():
    global _book
    if _book is None:
        import gspread
        client = gspread.service_account(filename=str(CREDENTIALS))
        _book = client.open_by_key(os.getenv("GOOGLE_SHEET_ID"))
    return _book


def _ws(name):
    return _spreadsheet().worksheet(name)


def _num(value, cast=int):
    try:
        return cast(float(str(value).replace(",", "").strip()))
    except (TypeError, ValueError):
        return cast(0)


def _safe(value):
    """يمنع حقن الصيغ: أي نص يبدأ بـ = + - @ يُكتب كنص عادي."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _today():
    return datetime.now().strftime("%Y-%m-%d")


def _next_row(ws):
    """أول صف فارغ بعد آخر رقم معرّف في العمود A (العناوين بالصف 4)."""
    return max(len(ws.col_values(1)), 4) + 1


def _write(ws, row, segments):
    """segments: [(العمود الأول، [القيم...]), ...]. نكتب الأعمدة المُدخلة فقط
    ونترك أعمدة الصيغ المحسوبة كما هي."""
    data = []
    for start, values in segments:
        end = chr(ord(start) + len(values) - 1)
        rng = f"{start}{row}" if start == end else f"{start}{row}:{end}{row}"
        data.append({"range": rng, "values": [[_safe(v) for v in values]]})
    ws.batch_update(data, value_input_option=INPUT)


def _read_inventory():
    rows = _ws("Inventory").get("A5:G504")
    items = []
    for i, row in enumerate(rows):
        row = list(row) + [""] * (7 - len(row))
        if not row[0]:
            continue
        items.append({
            "row": 5 + i, "sku": row[0], "product_id": row[1],
            "color": row[2], "size": row[3],
            "qty": _num(row[4]), "price": _num(row[5], float),
        })
    return items


# ---------------------------------------------------------------- قراءة
def delivery_fee():
    for row in _ws("Settings").get("A5:B14"):
        if len(row) >= 2 and row[0] == "Delivery_Fee_JOD":
            return _num(row[1], float)
    return 3.0


def check_stock(product_id, color, size, quantity=1):
    """يرجّع تفاصيل التركيبة (منتج + لون + مقاس) من ورقة Inventory."""
    for r in _read_inventory():
        if (r["product_id"] == product_id and r["color"] == color
                and r["size"] == size):
            return {"sku": r["sku"], "available_qty": r["qty"],
                    "unit_price": r["price"], "in_stock": r["qty"] >= quantity}
    return {"sku": None, "available_qty": 0, "unit_price": None, "in_stock": False}


def alternatives(product_id, size, quantity=1, exclude_color=None):
    """ألوان بديلة متوفرة لنفس المنتج والمقاس، من المخزون نفسه (مش من النموذج)."""
    return [
        {"color": r["color"], "sku": r["sku"],
         "available_qty": r["qty"], "unit_price": r["price"]}
        for r in _read_inventory()
        if r["product_id"] == product_id and r["size"] == size
        and r["color"] != exclude_color and r["qty"] >= quantity
    ]


def colors_for(product_id):
    """ألوان متوفرة (كمية أكبر من صفر) لمنتج، بدون تكرار."""
    colors = []
    for r in _read_inventory():
        if r["product_id"] == product_id and r["qty"] > 0 and r["color"] not in colors:
            colors.append(r["color"])
    return colors


# ---------------------------------------------------------------- كتابة
def record_pending_order(order, customer_phone, draft_pdf_path):
    """طلب بانتظار الموافقة: Orders + Order_Items + Invoices (مسودة). لا خصم مخزون."""
    with LOCK:
        oid = order["id"]
        cust = "WA-" + hashlib.sha256(customer_phone.encode()).hexdigest()[:6]
        pay = {"cash": "Cash", "cliq": "CliQ"}.get(order["payment"], order["payment"])

        ws = _ws("Orders")
        r = _next_row(ws)
        _write(ws, r, [
            ("A", [oid, _today(), cust, "WhatsApp", "Pending_Approval",
                   order.get("city", ""), order["address"], pay]),
            ("N", ["أنشأه الوكيل، بانتظار موافقة المالكة"]),
        ])

        wi = _ws("Order_Items")
        r = _next_row(wi)
        for k, it in enumerate(order["items"], start=1):
            _write(wi, r + k - 1, [
                ("A", [f"ITEM-{oid}-{k}", oid, it["sku"]]),
                ("E", [int(it["quantity"]), it["unit_price"]]),
                ("I", ["أنشأه الوكيل"]),
            ])

        wv = _ws("Invoices")
        r = _next_row(wv)
        _write(wv, r, [("A", [f"INV-{oid}-D", oid, "Draft", _today(), "Yes", "", "No",
                              "invoices/" + Path(draft_pdf_path).name])])


def deduct_stock(order):
    """بعد الموافقة فقط. يرجّع (True, "") أو (False, "السبب").
    - يعيد قراءة الكميات قبل الخصم بلحظة.
    - يرفض لو الطلب انخصم من قبل (خصم مرة واحدة).
    - لا يسمح بكمية سالبة، وكل شي أو لا شي (يفحص كل الأصناف قبل أي كتابة).
    - يكتب سجل الحركة قبل تعديل المخزون: لو صار خلل بالنص، ما بيصير خصم مزدوج."""
    with LOCK:
        oid = order["id"]
        mv = _ws("Stock_Movements")
        for row in mv.get("C5:E204"):
            row = list(row) + [""] * (3 - len(row))
            if row[0] == oid and row[2] == "Deduction":
                return False, "هذا الطلب انخصم من المخزون مسبقاً"

        need = {}
        for it in order["items"]:
            q = int(it["quantity"])
            if q <= 0:
                return False, "كمية غير صالحة"
            need[it["sku"]] = need.get(it["sku"], 0) + q

        inv = {r["sku"]: r for r in _read_inventory()}
        for sku, q in need.items():
            r = inv.get(sku)
            if r is None:
                return False, f"الصنف {sku} غير موجود بالمخزون"
            if r["qty"] < q:
                return False, f"الكمية غير كافية للصنف {sku}: المتاح {r['qty']} والمطلوب {q}"

        apr_id = f"APR-{oid}"
        r0 = _next_row(mv)
        for k, (sku, q) in enumerate(need.items()):
            before = inv[sku]["qty"]
            _write(mv, r0 + k, [("A", [f"MOV-{oid}-{k + 1}", _today(), oid, sku,
                                       "Deduction", q, before, before - q, apr_id,
                                       "خصم بعد موافقة المالكة (واتساب)"])])

        wi = _ws("Inventory")
        for sku, q in need.items():
            _write(wi, inv[sku]["row"], [("E", [inv[sku]["qty"] - q])])

        wa = _ws("Approval_Log")
        _write(wa, _next_row(wa), [
            ("A", [apr_id, oid, _today(), "Approved",
                   "موافقة المالكة عبر زر واتساب", "Store Owner"]),
            ("H", ["Approved via WhatsApp button; final invoice sent to customer"]),
        ])
        _set_order_status(oid, "Approved")
        return True, ""


def record_final_invoice(order, final_pdf_path):
    with LOCK:
        wv = _ws("Invoices")
        _write(wv, _next_row(wv), [
            ("A", [f"INV-{order['id']}-F", order["id"], "Final", _today(), "Yes",
                   _today(), "Yes", "invoices/" + Path(final_pdf_path).name])])


def record_rejection(order):
    with LOCK:
        wa = _ws("Approval_Log")
        _write(wa, _next_row(wa), [
            ("A", [f"APR-{order['id']}", order["id"], _today(), "Rejected",
                   "رفضت المالكة الطلب عبر زر واتساب", "Store Owner"]),
            ("H", ["Customer informed; no confirmation sent"]),
        ])
        _set_order_status(order["id"], "Rejected")


def _set_order_status(order_id, status):
    ws = _ws("Orders")
    ids = ws.col_values(1)
    if order_id in ids:
        _write(ws, ids.index(order_id) + 1, [("E", [status])])


if __name__ == "__main__":
    # فحص قراءة فقط: ما بيكتب شي بالشيت
    print("رسوم التوصيل:", delivery_fee())
    print(check_stock("PRD034", "بني", "L", 1))
    print(check_stock("PRD001", "كحلي", "M", 1))
    print("بدائل:", [a["color"] for a in alternatives("PRD001", "M", 1, "كحلي")])