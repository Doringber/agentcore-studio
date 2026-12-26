from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from .db import audit, row_to_dict, utcnow

TOOL_SCHEMAS = [
    {
        "name": "lookup_customer",
        "description": "Look up a customer by email, including tier and SLA contract.",
        "inputSchema": {
            "type": "object",
            "properties": {"email": {"type": "string"}},
            "required": ["email"],
        },
    },
    {
        "name": "get_customer_invoices",
        "description": "List invoices for a customer id.",
        "inputSchema": {
            "type": "object",
            "properties": {"customer_id": {"type": "string"}},
            "required": ["customer_id"],
        },
    },
    {
        "name": "create_support_ticket",
        "description": "Open a support ticket for a customer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "string"},
                "priority": {"type": "string"},
                "summary": {"type": "string"},
            },
            "required": ["customer_id", "priority", "summary"],
        },
    },
    {
        "name": "issue_refund",
        "description": "Issue a governed refund against an invoice.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "invoice_id": {"type": "string"},
                "amount": {"type": "number"},
                "reason": {"type": "string"},
            },
            "required": ["invoice_id", "amount", "reason"],
        },
    },
    {
        "name": "draft_customer_reply",
        "description": "Draft a customer-facing email reply.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "customer_email": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["customer_email", "subject", "body"],
        },
    },
]


def lookup_customer(conn: sqlite3.Connection, email: str) -> dict[str, Any]:
    customer = row_to_dict(
        conn.execute("SELECT * FROM customers WHERE lower(email) = lower(?)", (email,)).fetchone()
    )
    if not customer:
        return {"found": False, "email": email}
    contract = row_to_dict(
        conn.execute(
            "SELECT * FROM contracts WHERE customer_id = ? AND status = 'active'",
            (customer["id"],),
        ).fetchone()
    )
    safe = {
        "found": True,
        "id": customer["id"],
        "email": customer["email"],
        "name": customer["name"],
        "company": customer["company"],
        "tier": customer["tier"],
        "contract": contract,
    }
    return safe


def get_customer_invoices(conn: sqlite3.Connection, customer_id: str) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT id, customer_id, amount, currency, status, description, issued_at FROM invoices WHERE customer_id = ? ORDER BY issued_at DESC",
        (customer_id,),
    ).fetchall()
    return {"customer_id": customer_id, "invoices": [row_to_dict(r) for r in rows]}


def create_support_ticket(
    conn: sqlite3.Connection, customer_id: str, priority: str, summary: str
) -> dict[str, Any]:
    ticket_id = f"TCK-{uuid.uuid4().hex[:6].upper()}"
    created = utcnow()
    conn.execute(
        "INSERT INTO tickets VALUES (?, ?, ?, ?, ?, ?)",
        (ticket_id, customer_id, priority, summary, "open", created),
    )
    audit(
        conn,
        "mcp",
        "create_support_ticket",
        "ALLOW",
        {"ticket_id": ticket_id, "customer_id": customer_id, "priority": priority},
    )
    return {
        "ticket_id": ticket_id,
        "customer_id": customer_id,
        "priority": priority,
        "summary": summary,
        "status": "open",
        "created_at": created,
    }


def issue_refund(
    conn: sqlite3.Connection, invoice_id: str, amount: float, reason: str
) -> dict[str, Any]:
    invoice = row_to_dict(
        conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
    )
    if not invoice:
        return {"ok": False, "error": "invoice_not_found", "invoice_id": invoice_id}
    if amount <= 0 or amount > float(invoice["amount"]):
        return {
            "ok": False,
            "error": "invalid_amount",
            "invoice_id": invoice_id,
            "invoice_amount": invoice["amount"],
        }
    refund_id = f"RF-{uuid.uuid4().hex[:6].upper()}"
    created = utcnow()
    conn.execute(
        "INSERT INTO refunds VALUES (?, ?, ?, ?, ?, ?, ?)",
        (refund_id, invoice_id, invoice["customer_id"], amount, reason, "issued", created),
    )
    audit(
        conn,
        "mcp",
        "issue_refund",
        "ALLOW",
        {"refund_id": refund_id, "invoice_id": invoice_id, "amount": amount, "reason": reason},
    )
    return {
        "ok": True,
        "refund_id": refund_id,
        "invoice_id": invoice_id,
        "customer_id": invoice["customer_id"],
        "amount": amount,
        "reason": reason,
        "status": "issued",
    }


def draft_customer_reply(
    conn: sqlite3.Connection, customer_email: str, subject: str, body: str
) -> dict[str, Any]:
    audit(
        conn,
        "mcp",
        "draft_customer_reply",
        "ALLOW",
        {"customer_email": customer_email, "subject": subject},
    )
    return {
        "customer_email": customer_email,
        "subject": subject,
        "body": body,
        "status": "drafted",
    }


def invoice_by_id(conn: sqlite3.Connection, invoice_id: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone())


def customer_by_id(conn: sqlite3.Connection, customer_id: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone())
