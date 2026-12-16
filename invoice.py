# -*- coding: utf-8 -*-
import os
from datetime import datetime
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

import arabic_reshaper
from bidi.algorithm import get_display


# =====================================
# 1. PROJECT SETTINGS
# =====================================

DELIVERY_FEE = 3.0          # القيمة الافتراضية؛ يمرّر الوكيل القيمة الحقيقية من Settings

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "invoices"

OUTPUT_DIR.mkdir(exist_ok=True)


# =====================================
# 2. ARABIC FONT
# =====================================

font_paths = [
    BASE_DIR / "fonts" / "Amiri-Regular.ttf",
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("C:/Windows/Fonts/tahoma.ttf"),
    # Linux / macOS (حتى يعمل الكود خارج ويندوز)
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf"),
    Path("/Library/Fonts/Arial Unicode.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
]

font_path = next(
    (path for path in font_paths if path.exists()),
    None
)

if font_path is None:
    raise FileNotFoundError(
        "Arabic font not found. Add Amiri-Regular.ttf "
        "inside the fonts folder."
    )

pdfmetrics.registerFont(
    TTFont("Arabic", str(font_path))
)


# =====================================
# 3. ARABIC TEXT FORMAT
# =====================================

def ar(text):
    text = str(text)
    reshaped_text = arabic_reshaper.reshape(text)
    return get_display(reshaped_text)


def wrap_ar(text, font, size, max_width):
    """يقسم السطر الطويل إلى أسطر تتسع للصفحة (التقسيم على النص المنطقي قبل التشكيل)."""
    lines, current = [], ""
    for word in str(text).split(" "):
        trial = (current + " " + word).strip()
        if pdfmetrics.stringWidth(ar(trial), font, size) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


# =====================================
# 4. CALCULATE ORDER
# =====================================

PAYMENT_KEYS = {"cash": "cash", "كاش": "cash", "نقد": "cash", "cliq": "cliq"}
PAYMENT_TEXT = {"cash": "كاش", "cliq": "CliQ"}


def payment_key(order):
    """يقبل cash / Cash / كاش / CliQ ويرجع cash أو cliq (أو None إذا غير صالح)."""
    return PAYMENT_KEYS.get(str(order.get("payment", "")).strip().lower())


def calculate_order(items, delivery_fee=None):

    subtotal = 0

    for item in items:
        subtotal += item["unit_price"] * item["quantity"]

    delivery = DELIVERY_FEE if delivery_fee is None else float(delivery_fee)

    total = subtotal + delivery

    return {
        "subtotal": subtotal,
        "delivery": delivery,
        "total": total
    }


def validate_order(order):

    # receiving_date اختياري: الوكيل لا يعد بموعد، والمالكة تحدده عند الموافقة
    required_fields = [
        "id",
        "name",
        "address",
        "items",
        "payment",
        "order_date"
    ]

    for field in required_fields:
        if field not in order:
            raise ValueError(f"Missing order field: {field}")

    if not isinstance(order["items"], list) or not order["items"]:
        raise ValueError("Items must be a non-empty list")

    for item in order["items"]:
        item_fields = [
            "product", "color", "size",
            "quantity", "unit_price"
        ]

        for field in item_fields:
            if field not in item:
                raise ValueError(f"Missing item field: {field}")

        if not isinstance(item["quantity"], int) or item["quantity"] <= 0:
            raise ValueError("Invalid quantity")

        if item["unit_price"] < 0:
            raise ValueError("Invalid unit price")

    if payment_key(order) is None:
        raise ValueError("Payment must be cash or cliq")

    for field in ("order_date", "receiving_date"):
        value = order.get(field)
        if value in (None, "") and field == "receiving_date":
            continue
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except (TypeError, ValueError):
            raise ValueError(f"Invalid date format for {field}. Use YYYY-MM-DD")

    return True


# =====================================
# 5. CREATE INVOICE PDF
# =====================================

def _footer(c, width):
    c.setStrokeColor(colors.HexColor("#17365D"))
    c.line(45, 75, width - 45, 75)

    c.setFont("Helvetica", 10)
    c.setFillColor(colors.grey)

    c.drawCentredString(
        width / 2,
        55,
        "Thank you for your order"
    )


def make_invoice(order, draft=True, delivery_fee=None):
    validate_order(order)

    totals = calculate_order(order["items"], delivery_fee)

    invoice_type = "DRAFT" if draft else "FINAL"

    file_name = f"{invoice_type}_{order['id']}.pdf"

    file_path = OUTPUT_DIR / file_name

    c = canvas.Canvas(
        str(file_path),
        pagesize=A4
    )

    width, height = A4

    # Background
    c.setFillColor(colors.white)
    c.rect(0, 0, width, height, fill=1, stroke=0)

    # Header
    c.setFillColor(colors.HexColor("#17365D"))
    c.rect(0, height - 120, width, 120, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Arabic", 25)

    c.drawRightString(
        width - 45,
        height - 65,
        ar("فاتورة")
    )

    c.setFont("Helvetica-Bold", 12)

    c.drawString(
        45,
        height - 65,
        invoice_type
    )

    # Invoice information
    y = height - 165

    if draft:
        c.setFillColor(colors.HexColor("#D97706"))
        c.setFont("Helvetica-Bold", 28)
        c.drawCentredString(
            width / 2,
            height / 2,
            "DRAFT"
        )

    lines = [
        ("رقم الطلب", order["id"]),
        ("اسم الزبونة", order["name"]),
        ("العنوان", order["address"]),
    ]

    for index, item in enumerate(order["items"], start=1):

        item_details = (
            f"{item['product']} - "
            f"{item['color']} - "
            f"{item['size']} - "
            f"الكمية: {item['quantity']} - "
            f"السعر: {item['unit_price']:.2f} - "
            f"الإجمالي: {item['unit_price'] * item['quantity']:.2f}"
        )

        lines.append(
            (f"الصنف {index}", item_details)
        )

    receiving = order.get("receiving_date") or "تحددها المالكة"

    lines.extend([
        ("مجموع المنتجات", f"{totals['subtotal']:.2f} دينار"),
        ("التوصيل", f"{totals['delivery']:.2f} دينار"),
        ("المجموع النهائي", f"{totals['total']:.2f} دينار"),
        ("طريقة الدفع", PAYMENT_TEXT[payment_key(order)]),
        ("تاريخ الطلب", order["order_date"]),
        ("تاريخ الاستلام", receiving),
    ])

    max_w = width - 55 - 45

    c.setFillColor(colors.black)
    c.setFont("Arabic", 14)

    for label, value in lines:

        for part in wrap_ar(f"{label}: {value}", "Arabic", 14, max_w):

            if y < 110:                      # صفحة جديدة بدل الكتابة فوق التذييل
                _footer(c, width)
                c.showPage()
                y = height - 80
                c.setFillColor(colors.black)
                c.setFont("Arabic", 14)

            c.drawRightString(
                width - 55,
                y,
                ar(part)
            )

            y -= 24

        y -= 8

    _footer(c, width)

    c.save()

    print(f"Invoice created: {file_path}")

    return str(file_path)


# =====================================
# 6. TEST ORDER
# =====================================

if __name__ == "__main__":

    order = {
        "id": "ORD-001",
        "name": "رنا",
        "address": "عمان",
        "items": [
            {"product": "فستان", "color": "أسود", "size": "M", "quantity": 2, "unit_price": 18},
            {"product": "عباية", "color": "أسود", "size": "L", "quantity": 1, "unit_price": 25},
            {"product": "ترنج", "color": "وردي", "size": "M", "quantity": 3, "unit_price": 12},
        ],
        "payment": "cliq",
        "order_date": "2026-12-11",
        "receiving_date": "2026-12-14"
    }

    make_invoice(order, draft=True)
    make_invoice(order, draft=False)

    print("Invoice system completed!")
