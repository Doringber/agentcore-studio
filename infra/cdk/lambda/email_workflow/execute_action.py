"""ExecuteApprovedAction: issue the governed action and draft the final reply."""

from __future__ import annotations

import os
import uuid
from typing import Any

from common import draft_reply, merge_state, utcnow


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    intent = event.get("intent") or "general"
    approval = event.get("approval") or {}
    granted = bool(event.get("approvalGranted") or approval.get("decision") == "approve")
    refund = None
    ticket = None

    if intent == "refund":
        proposed = event.get("proposed_refund") or {}
        amount = float(proposed.get("amount") or 0)
        refund = {
            "ok": True,
            "refund_id": f"RF-{uuid.uuid4().hex[:6].upper()}",
            "invoice_id": proposed.get("invoice_id"),
            "amount": amount,
            "reason": proposed.get("reason"),
            "status": "issued",
            "approval_granted": granted or amount <= 200,
        }
    elif intent == "sla_outage":
        ticket = {
            "ticket_id": f"TCK-{uuid.uuid4().hex[:6].upper()}",
            "priority": "P1",
            "status": "open",
            "summary": (event.get("email") or {}).get("subject") or "Production outage",
        }

    state = merge_state(
        event,
        refund=refund,
        ticket=ticket,
        status="completed",
        policyDecision="ALLOW",
        approvalGranted=granted,
        step="ExecuteApprovedAction",
        completed_at=utcnow(),
    )
    state["reply"] = draft_reply(state)
    _mark_approval_completed(event.get("approval_id") or approval.get("approval_id"), state)
    return state


def _mark_approval_completed(approval_id: str | None, state: dict[str, Any]) -> None:
    table_name = os.environ.get("APPROVALS_TABLE_NAME", "").strip()
    if not approval_id or not table_name:
        return
    try:
        import boto3

        table = boto3.resource("dynamodb").Table(table_name)
        table.update_item(
            Key={"approval_id": approval_id},
            UpdateExpression="SET #s = :s, decided_at = :d, follow_up_status = :f",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":s": "approved",
                ":d": utcnow(),
                ":f": state.get("status"),
            },
        )
    except Exception:
        return
