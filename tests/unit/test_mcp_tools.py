from pathlib import Path

from app.db import db_session, init_db
from app.mcp_tools import get_customer_invoices, issue_refund, lookup_customer


def test_lookup_and_invoices(tmp_path: Path):
    db = tmp_path / "org.db"
    init_db(db, reset=True)
    with db_session(db) as conn:
        customer = lookup_customer(conn, "maya.chen@northwind.example")
        assert customer["found"]
        assert customer["tier"] == "VIP"
        invoices = get_customer_invoices(conn, customer["id"])
        ids = {row["id"] for row in invoices["invoices"]}
        assert "INV-1042" in ids


def test_issue_refund_writes_audit(tmp_path: Path):
    db = tmp_path / "org.db"
    init_db(db, reset=True)
    with db_session(db) as conn:
        result = issue_refund(conn, "INV-1042", 120, "duplicate")
        assert result["ok"]
        count = conn.execute("SELECT COUNT(*) AS n FROM refunds").fetchone()["n"]
        assert count == 1
        audit = conn.execute("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'issue_refund'").fetchone()["n"]
        assert audit >= 1


def test_unknown_customer(tmp_path: Path):
    db = tmp_path / "org.db"
    init_db(db, reset=True)
    with db_session(db) as conn:
        customer = lookup_customer(conn, "nobody@unknown.example")
        assert customer["found"] is False
