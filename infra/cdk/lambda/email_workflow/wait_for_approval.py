"""Persist the Step Functions task token so MCP / API callers can resume later."""

from __future__ import annotations

import os
import uuid
from typing import Any

from common import draft_reply, merge_state, utcnow


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    table_name = os.environ["APPROVALS_TABLE_NAME"]
    task_token = event["taskToken"]
    state = event.get("state") or {}
    approval_id = f"apr_{uuid.uuid4().hex[:12]}"
    email = state.get("email") or {}
    item = {
        "approval_id": approval_id,
        "task_token": task_token,
        "execution_arn": state.get("executionArn") or event.get("executionArn") or "",
        "status": "pending",
        "policy_decision": "REQUIRE_APPROVAL",
        "email": email,
        "proposed_refund": state.get("proposed_refund") or {},
        "intent": state.get("intent"),
        "guardrails": state.get("guardrails") or {},
        "evaluation": state.get("evaluation") or {},
        "workflow_state": {k: v for k, v in state.items() if k != "taskToken"},
        "created_at": utcnow(),
        "subject": email.get("subject"),
        "from_email": email.get("from_email"),
        "amount": (state.get("proposed_refund") or {}).get("amount"),
    }

    import boto3

    table = boto3.resource("dynamodb").Table(table_name)
    table.put_item(Item=_to_dynamo(item))

    pending_state = merge_state(
        state,
        approval_id=approval_id,
        status="pending_approval",
        policyDecision="REQUIRE_APPROVAL",
        step="WaitForHumanApproval",
    )
    pending_state["reply"] = draft_reply(pending_state)
    # Return value is ignored by waitForTaskToken; DynamoDB is the source of truth.
    return {
        "approval_id": approval_id,
        "status": "pending_approval",
        "stored": True,
    }


def _to_dynamo(value: Any) -> Any:
    if isinstance(value, float):
        from decimal import Decimal

        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_to_dynamo(v) for v in value]
    return value
