"""SQLite storage: pending orders and the approval log."""
import hashlib, json, sqlite3
from datetime import datetime
import config


def _conn():
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS orders(
            order_id TEXT, version TEXT, order_json TEXT, customer_phone TEXT,
            status TEXT, created_at TEXT, PRIMARY KEY(order_id, version));
        CREATE TABLE IF NOT EXISTS approval_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, order_id TEXT,
            version TEXT, actor TEXT, event TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS processed_messages(msg_id TEXT PRIMARY KEY);
        """)


def version_of(order):
    """Short hash of the order content. Any edit -> new version -> old buttons stop working."""
    return hashlib.sha256(json.dumps(order, sort_keys=True, ensure_ascii=False)
                          .encode()).hexdigest()[:8]


def log(order_id, version, actor, event, detail=""):
    with _conn() as c:
        c.execute("INSERT INTO approval_log(ts,order_id,version,actor,event,detail) "
                  "VALUES(?,?,?,?,?,?)",
                  (datetime.now().isoformat(timespec="seconds"), order_id, version,
                   actor, event, detail))


def add_pending(order, customer_phone):
    v = version_of(order)
    with _conn() as c:
        # a newer version supersedes any older pending version of the same order
        c.execute("UPDATE orders SET status='superseded' WHERE order_id=? AND status='pending'",
                  (order["id"],))
        c.execute("INSERT OR REPLACE INTO orders VALUES(?,?,?,?,?,?)",
                  (order["id"], v, json.dumps(order, ensure_ascii=False), customer_phone,
                   "pending", datetime.now().isoformat(timespec="seconds")))
    return v


def get(order_id, version):
    with _conn() as c:
        r = c.execute("SELECT * FROM orders WHERE order_id=? AND version=?",
                      (order_id, version)).fetchone()
    return dict(r) if r else None


def decide(order_id, version, new_status):
    """Atomically move pending -> approved/rejected. Returns True only for the FIRST call."""
    with _conn() as c:
        cur = c.execute("UPDATE orders SET status=? WHERE order_id=? AND version=? "
                        "AND status='pending'", (new_status, order_id, version))
        return cur.rowcount == 1


def next_order_id():
    with _conn() as c:
        n = c.execute("SELECT COUNT(DISTINCT order_id) FROM orders").fetchone()[0]
    return f"ORD-{n + 1:03d}"


def first_time(msg_id):
    """True only the first time a WhatsApp message id is seen (Meta may re-deliver the same message)."""
    if not msg_id:
        return True
    with _conn() as c:
        cur = c.execute("INSERT OR IGNORE INTO processed_messages VALUES(?)", (msg_id,))
        return cur.rowcount == 1
