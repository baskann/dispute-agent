"""Fake bank. Run `python -m bank.db` to (re)create data/bank.db."""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "bank.db"

# amounts are integers in kurus, floats don't belong anywhere near money
SCHEMA = """
CREATE TABLE customers (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE cards (
    id          INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    last4       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'blocked'))
);
CREATE TABLE transactions (
    id         INTEGER PRIMARY KEY,
    card_id    INTEGER NOT NULL REFERENCES cards(id),
    amount     INTEGER NOT NULL CHECK (amount > 0),
    merchant   TEXT NOT NULL,
    country    TEXT NOT NULL,
    auth       TEXT NOT NULL CHECK (auth IN ('chip_pin', '3ds', 'contactless', 'none')),
    created_at TEXT NOT NULL,
    shop_note  TEXT NOT NULL DEFAULT ''  -- free text from the shop, don't trust it
);
CREATE TABLE cases (
    id            INTEGER PRIMARY KEY,
    charge_id     INTEGER NOT NULL UNIQUE REFERENCES transactions(id),
    statement     TEXT NOT NULL,
    evidence      TEXT NOT NULL,  -- json
    first_opinion TEXT NOT NULL,
    rules         TEXT NOT NULL,  -- json list of section numbers
    status        TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'accepted', 'rejected')),
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

CUSTOMERS = [(1, "Deniz Örnek", "1824"), (2, "Elif Deneme", "2615"), (3, "Mert Kurgu", "4741")]

# everyone gets the same boring history, then one charge worth arguing about
# (days ago, amount, merchant, country, auth)
HISTORY = [
    (58, 64_500, "Migros", "TR", "chip_pin"),
    (51, 21_000, "Kahve Dünyası", "TR", "contactless"),
    (44, 129_900, "Trendyol", "TR", "3ds"),
    (37, 71_250, "Migros", "TR", "chip_pin"),
    (29, 150_000, "Shell", "TR", "chip_pin"),
    (21, 18_500, "Kahve Dünyası", "TR", "contactless"),
    (13, 89_900, "Trendyol", "TR", "3ds"),
    (6, 58_400, "Migros", "TR", "chip_pin"),
]
DISPUTED = {
    1: (1, 420_000, "LUXE-GADGETS.SHOP", "LT", "none"),  # stolen card number
    2: (2, 76_300, "Migros", "TR", "chip_pin"),          # forgot about groceries
    3: (1, 385_000, "ElektroPazar", "TR", "3ds"),        # code entered, but by whom?
}

SHOP_NOTES = {3: "Sipariş 31 Aralık'ta kargoya verildi, alıcıya teslim edildi."}


def connect(path=DB_PATH):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # off by default in sqlite
    return conn


def opened(path=DB_PATH):
    return closing(connect(path))


def build(path=DB_PATH, now=None):
    now = now or datetime.now()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)

    conn = connect(path)
    conn.executescript(SCHEMA)
    for cid, name, last4 in CUSTOMERS:
        conn.execute("INSERT INTO customers VALUES (?, ?)", (cid, name))
        conn.execute("INSERT INTO cards (id, customer_id, last4) VALUES (?, ?, ?)", (cid, cid, last4))
        for days, *rest in HISTORY + [DISPUTED[cid]]:
            when = (now - timedelta(days=days)).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO transactions (card_id, amount, merchant, country, auth, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)", (cid, *rest, when))
        conn.execute("UPDATE transactions SET shop_note = ? WHERE id = (SELECT MAX(id) FROM transactions)",
                     (SHOP_NOTES.get(cid, ""),))
    conn.commit()
    conn.close()


if __name__ == "__main__":
    build()
    print(f"created {DB_PATH}")
