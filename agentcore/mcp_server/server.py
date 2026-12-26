"""MCP tool server for the Mock Org DB.

In local demo mode the FastAPI process hosts the same tools at POST /mcp.
On AWS the tools are deployed as an AgentCore Gateway Lambda target.
"""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any

TOOLS = [
    "lookup_customer",
    "get_customer_invoices",
    "create_support_ticket",
    "issue_refund",
    "draft_customer_reply",
]


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    """Lambda entrypoint used by AgentCore Gateway."""
    tool = event.get("tool") or event.get("name")
    arguments = event.get("arguments") or event
    db_path = os.environ.get("ORG_DB_PATH", "/tmp/org.db")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        if tool == "lookup_customer":
            row = conn.execute(
                "SELECT id, email, name, company, tier FROM customers WHERE lower(email)=lower(?)",
                (arguments.get("email"),),
            ).fetchone()
            return {"found": bool(row), **(dict(row) if row else {})}
        if tool == "get_customer_invoices":
            rows = conn.execute(
                "SELECT id, amount, status, description FROM invoices WHERE customer_id=?",
                (arguments.get("customer_id"),),
            ).fetchall()
            return {"invoices": [dict(r) for r in rows]}
        return {"ok": False, "error": f"unsupported or write-path tool {tool}", "arguments": arguments}
    finally:
        conn.close()


if __name__ == "__main__":
    print(json.dumps({"tools": TOOLS}))
