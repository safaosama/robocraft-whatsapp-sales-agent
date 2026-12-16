import json
import time
import warnings

from openpyxl import load_workbook

from extract import extract, WORKBOOK

warnings.filterwarnings("ignore")
N = 15  # عدد الرسائل


def load_tests():
    wb = load_workbook(WORKBOOK, read_only=True, data_only=True)
    rows = list(wb["Messages_TestSet"].iter_rows(values_only=True))
    h = next(i for i, r in enumerate(rows) if r and r[0] == "Test_ID")
    head = rows[h]
    data = [dict(zip(head, r)) for r in rows[h + 1:] if r and str(r[0]).startswith("T")]
    wb.close()
    return data


def norm(v):
    return v.lower() if isinstance(v, str) else v


tests = [t for t in load_tests() if t["Intent_Category"] != "New_Order"][:N]
passed_total = 0
counted = 0

for t in tests:
    try:
        exp = json.loads(t["Expected_Extracted_Fields"])
    except Exception:
        print(t["Test_ID"], "تخطّيت (المتوقع مش JSON)")
        continue

    msg = t["Customer_Message_JO"]
    ctx = t.get("Prior_Context")
    if ctx and ctx != "-":
        msg = f"{ctx}\nرسالة الزبونة: {msg}"

    got = extract(msg)
    item = (got.get("items") or [{}])[0]
    actual = {
        "Product_ID": item.get("product_id"),
        "Color": item.get("color"),
        "Size": item.get("size"),
        "Quantity": item.get("quantity"),
        "City": got.get("city"),
        "Customer_Name": got.get("name"),
        "Payment_Method": got.get("payment"),
    }
    # نقارن فقط الحقول اللي الشيت بتتوقعها
    failed = [k for k in actual if k in exp and norm(actual[k]) != norm(exp[k])]
    counted += 1
    passed_total += not failed
    print(t["Test_ID"], "OK" if not failed else "FAIL", failed)
    time.sleep(1)

print(f"\n{passed_total}/{counted} صحيحة")
