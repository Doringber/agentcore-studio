"""Record a human rejection after SendTaskFailure resumes the wait state."""

from __future__ import annotations

import os
from typing import Any

from common import draft_reply, merge_state, utcnow


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    error = event.get("error") or {}
    state = event.get("state") or event
    approval_id = state.get("approval_id") or event.get("approval_id")
    if not approval_id:
        approval_id = _lookup_approval_id(state.get("executionArn") or event.get("executionArn"))
        if approval_id:
            state = {**state, "approval_id": approval_id}
    merged = merge_state(
        state,
        status="rejected",
        policyDecision="DENY",
        approval={"required": True, "granted": False, "decision": "reject"},
        step="RejectedByHuman",
        completed_at=utcnow(),
        rejection=error,
        audit={"action": "human_reject", "decision": "DENY", "approval_id": approval_id},
    )
    merged["reply"] = draft_reply(merged)
    _mark_rejected(approval_id)
    return merged


def _lookup_approval_id(execution_arn: str | None) -> str | None:
    table_name = os.environ.get("APPROVALS_TABLE_NAME", "").strip()
    if not execution_arn or not table_name:
        return None
    try:
        import boto3
        from boto3.dynamodb.conditions import Key

        table = boto3.resource("dynamodb").Table(table_name)
        response = table.query(
            IndexName="executionArn-index",
            KeyConditionExpression=Key("execution_arn").eq(execution_arn),
            Limit=1,
        )
        items = response.get("Items") or []
        if items:
            return items[0].get("approval_id")
    except Exception:
        return None
    return None


def _mark_rejected(approval_id: str | None) -> None:
    table_name = os.environ.get("APPROVALS_TABLE_NAME", "").strip()
    if not approval_id or not table_name:
        return
    try:
        import boto3

        table = boto3.resource("dynamodb").Table(table_name)
        table.update_item(
            Key={"approval_id": approval_id},
            UpdateExpression="SET #s = :s, decided_at = :d",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": "rejected", ":d": utcnow()},
        )
    except Exception:
        return
