from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import settings

_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
  id TEXT PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  company TEXT NOT NULL,
  tier TEXT NOT NULL,
  phone TEXT,
  card_last4 TEXT
);

CREATE TABLE IF NOT EXISTS contracts (
  id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  plan TEXT NOT NULL,
  sla_response_minutes INTEGER NOT NULL,
  sla_restore_hours INTEGER NOT NULL,
  status TEXT NOT NULL,
  FOREIGN KEY(customer_id) REFERENCES customers(id)
);

CREATE TABLE IF NOT EXISTS invoices (
  id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  amount REAL NOT NULL,
  currency TEXT NOT NULL,
  status TEXT NOT NULL,
  description TEXT NOT NULL,
  issued_at TEXT NOT NULL,
  FOREIGN KEY(customer_id) REFERENCES customers(id)
);

CREATE TABLE IF NOT EXISTS tickets (
  id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  priority TEXT NOT NULL,
  summary TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY(customer_id) REFERENCES customers(id)
);

CREATE TABLE IF NOT EXISTS refunds (
  id TEXT PRIMARY KEY,
  invoice_id TEXT NOT NULL,
  customer_id TEXT NOT NULL,
  amount REAL NOT NULL,
  reason TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  decision TEXT,
  detail TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS studio_state (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

SEED_CUSTOMERS = [
    ("cus_maya", "maya.chen@northwind.example", "Maya Chen", "Northwind Traders", "VIP", "+1-415-555-0142", "4242"),
    ("cus_jordan", "jordan.hale@contoso.example", "Jordan Hale", "Contoso Ltd", "Enterprise", "+1-206-555-0198", "1881"),
    ("cus_sam", "sam.ortiz@fabrikam.example", "Sam Ortiz", "Fabrikam", "Standard", "+1-312-555-0110", "9012"),
    ("cus_priya", "priya.nair@adventure.example", "Priya Nair", "Adventure Works", "Enterprise", "+1-617-555-0164", "5531"),
    ("cus_lee", "lee.park@wideworld.example", "Lee Park", "Wide World Importers", "VIP", "+1-503-555-0177", "7720"),
]

SEED_CONTRACTS = [
    ("ctr_maya", "cus_maya", "VIP Success", 60, 8, "active"),
    ("ctr_jordan", "cus_jordan", "Enterprise Platinum", 15, 4, "active"),
    ("ctr_sam", "cus_sam", "Standard", 480, 48, "active"),
    ("ctr_priya", "cus_priya", "Enterprise Gold", 30, 8, "active"),
    ("ctr_lee", "cus_lee", "VIP Success", 60, 8, "active"),
]

SEED_INVOICES = [
    ("INV-1042", "cus_maya", 120.00, "USD", "paid", "Duplicate platform seat charge", "2026-12-02"),
    ("INV-1043", "cus_maya", 480.00, "USD", "paid", "VIP success retainer", "2026-11-01"),
    ("INV-2088", "cus_jordan", 850.00, "USD", "paid", "Annual enterprise license", "2026-12-10"),
    ("INV-2089", "cus_jordan", 2400.00, "USD", "paid", "Premium support add-on", "2026-10-01"),
    ("INV-3011", "cus_sam", 45.00, "USD", "paid", "Starter workspace", "2026-12-12"),
    ("INV-4102", "cus_priya", 199.00, "USD", "paid", "Overage compute", "2026-12-08"),
    ("INV-5200", "cus_lee", 175.00, "USD", "paid", "Duplicate usage invoice", "2026-12-14"),
]

SEED_TICKETS = [
    ("TCK-1001", "cus_sam", "P3", "Cannot reset workspace password", "open", "2026-12-18T09:12:00Z"),
    ("TCK-1002", "cus_priya", "P2", "Intermittent webhook delays", "investigating", "2026-12-20T14:40:00Z"),
]


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or settings.resolved_db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None, reset: bool = False) -> None:
    path = db_path or settings.resolved_db_path
    with _LOCK:
        if reset and path.exists():
            path.unlink()
        with db_session(path) as conn:
            conn.executescript(SCHEMA)
            count = conn.execute("SELECT COUNT(*) AS n FROM customers").fetchone()["n"]
            if count == 0:
                conn.executemany(
                    "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?, ?)",
                    SEED_CUSTOMERS,
                )
                conn.executemany(
                    "INSERT INTO contracts VALUES (?, ?, ?, ?, ?, ?)",
                    SEED_CONTRACTS,
                )
                conn.executemany(
                    "INSERT INTO invoices VALUES (?, ?, ?, ?, ?, ?, ?)",
                    SEED_INVOICES,
                )
                conn.executemany(
                    "INSERT INTO tickets VALUES (?, ?, ?, ?, ?, ?)",
                    SEED_TICKETS,
                )
                audit(conn, "system", "seed_db", "ALLOW", {"customers": len(SEED_CUSTOMERS)})


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    decision: str | None,
    detail: dict[str, Any],
) -> None:
    conn.execute(
        "INSERT INTO audit_log (ts, actor, action, decision, detail) VALUES (?, ?, ?, ?, ?)",
        (utcnow(), actor, action, decision, json.dumps(detail, default=str)),
    )


def get_state(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM studio_state WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    return json.loads(row["value"])


def set_state(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO studio_state(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )
