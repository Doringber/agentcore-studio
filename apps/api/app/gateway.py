from __future__ import annotations

import sqlite3
from typing import Any

from .db import audit
from .mcp_tools import (
    TOOL_SCHEMAS,
    create_support_ticket,
    customer_by_id,
    draft_customer_reply,
    get_customer_invoices,
    invoice_by_id,
    issue_refund,
    lookup_customer,
)
from .policy import Decision, PolicyEngine

DEFAULT_PRINCIPAL = {
    "id": "studio-agent",
    "scopes": ["org:read", "ticket:write", "refund:write", "reply:write"],
}


class LocalGateway:
    """Local stand-in for AgentCore Gateway + Cedar Policy Engine."""

    def __init__(self, engine: PolicyEngine, principal: dict[str, Any] | None = None) -> None:
        self.engine = engine
        self.principal = principal or DEFAULT_PRINCIPAL

    def list_tools(self) -> list[dict[str, Any]]:
        return TOOL_SCHEMAS

    def call(
        self,
        conn: sqlite3.Connection,
        tool: str,
        arguments: dict[str, Any],
        request_flags: dict[str, Any],
        approval_granted: bool = False,
    ) -> dict[str, Any]:
        context = self._build_context(conn, tool, arguments, request_flags, approval_granted)
        decision = self.engine.evaluate(tool, context)
        audit(
            conn,
            self.principal["id"],
            f"gateway:{tool}",
            decision.decision,
            {"arguments": arguments, "decision": decision.to_dict()},
        )
        result: dict[str, Any] = {
            "tool": tool,
            "arguments": arguments,
            "decision": decision.to_dict(),
            "output": None,
        }
        if decision.decision == "ALLOW":
            result["output"] = self._invoke(conn, tool, arguments)
        elif decision.decision == "REQUIRE_APPROVAL":
            result["output"] = {
                "status": "PENDING_APPROVAL",
                "reason": decision.reason,
                "invoice_id": arguments.get("invoice_id"),
                "amount": arguments.get("amount"),
            }
        else:
            result["output"] = {"status": "DENIED", "reason": decision.reason}
        return result

    def test_policy(
        self,
        conn: sqlite3.Connection,
        tool: str,
        arguments: dict[str, Any],
        request_flags: dict[str, Any] | None = None,
        approval_granted: bool = False,
        scopes: list[str] | None = None,
    ) -> Decision:
        principal = dict(self.principal)
        if scopes is not None:
            principal["scopes"] = scopes
        original = self.principal
        self.principal = principal
        try:
            context = self._build_context(
                conn, tool, arguments, request_flags or {}, approval_granted
            )
            return self.engine.evaluate(tool, context)
        finally:
            self.principal = original

    def _build_context(
        self,
        conn: sqlite3.Connection,
        tool: str,
        arguments: dict[str, Any],
        request_flags: dict[str, Any],
        approval_granted: bool,
    ) -> dict[str, Any]:
        customer = {"found": False, "tier": None, "id": None}
        invoice = {"found": False, "amount": None, "id": None}

        if tool == "lookup_customer":
            found = lookup_customer(conn, str(arguments.get("email", "")))
            customer = {
                "found": bool(found.get("found")),
                "tier": found.get("tier"),
                "id": found.get("id"),
            }
        elif tool == "get_customer_invoices":
            row = customer_by_id(conn, str(arguments.get("customer_id", "")))
            if row:
                customer = {"found": True, "tier": row["tier"], "id": row["id"]}
        elif tool in {"create_support_ticket", "issue_refund"}:
            if tool == "create_support_ticket":
                row = customer_by_id(conn, str(arguments.get("customer_id", "")))
                if row:
                    customer = {"found": True, "tier": row["tier"], "id": row["id"]}
            if tool == "issue_refund":
                inv = invoice_by_id(conn, str(arguments.get("invoice_id", "")))
                if inv:
                    invoice = {
                        "found": True,
                        "amount": inv["amount"],
                        "id": inv["id"],
                        "customer_id": inv["customer_id"],
                    }
                    row = customer_by_id(conn, inv["customer_id"])
                    requested_customer = arguments.get("customer_id")
                    if requested_customer and requested_customer != inv["customer_id"]:
                        invoice = {"found": False, "amount": None, "id": inv["id"]}
                    elif row:
                        customer = {"found": True, "tier": row["tier"], "id": row["id"]}

        return {
            "principal": self.principal,
            "input": arguments,
            "customer": customer,
            "invoice": invoice,
            "approval": {"granted": approval_granted},
            "request": {
                "prompt_injection": bool(request_flags.get("prompt_injection")),
                "pii_export": bool(request_flags.get("pii_export")),
                "denied_topic": bool(request_flags.get("denied_topic")),
            },
        }

    def _invoke(self, conn: sqlite3.Connection, tool: str, arguments: dict[str, Any]) -> Any:
        if tool == "lookup_customer":
            return lookup_customer(conn, str(arguments["email"]))
        if tool == "get_customer_invoices":
            return get_customer_invoices(conn, str(arguments["customer_id"]))
        if tool == "create_support_ticket":
            return create_support_ticket(
                conn,
                str(arguments["customer_id"]),
                str(arguments["priority"]),
                str(arguments["summary"]),
            )
        if tool == "issue_refund":
            return issue_refund(
                conn,
                str(arguments["invoice_id"]),
                float(arguments["amount"]),
                str(arguments["reason"]),
            )
        if tool == "draft_customer_reply":
            return draft_customer_reply(
                conn,
                str(arguments["customer_email"]),
                str(arguments["subject"]),
                str(arguments["body"]),
            )
        return {"status": "DENIED", "reason": f"Unknown tool {tool}"}
