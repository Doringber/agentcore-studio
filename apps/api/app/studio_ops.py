"""Shared studio operations used by the REST API and the MCP server."""

from __future__ import annotations

from typing import Any

import aws_bridge

from .db import db_session, init_db
from .presets import PRESET_EMAILS
from .workflow import StudioRuntime

ROLE_FIXTURES = {
    "vip": {"invoice_id": "INV-1042", "customer_id": "cus_maya", "email": "maya.chen@northwind.example"},
    "enterprise": {"invoice_id": "INV-2088", "customer_id": "cus_jordan", "email": "jordan.hale@contoso.example"},
    "standard": {"invoice_id": "INV-3011", "customer_id": "cus_sam", "email": "sam.ortiz@fabrikam.example"},
}


def ensure_db() -> None:
    init_db()


def list_email_scenarios() -> list[dict[str, Any]]:
    return [
        {
            "id": preset["id"],
            "title": preset["title"],
            "description": f"{preset['from_name']} · {preset['subject']}",
            "from_email": preset["from_email"],
            "subject": preset["subject"],
        }
        for preset in PRESET_EMAILS
    ]


def _preset_by_id(scenario_id: str) -> dict[str, Any]:
    for preset in PRESET_EMAILS:
        if preset["id"] == scenario_id:
            return dict(preset)
    raise ValueError(f"Unknown scenario_id: {scenario_id}")


def _summarize_run(run: dict[str, Any]) -> dict[str, Any]:
    reply = run.get("reply") or {}
    pending = run.get("status") == "pending_approval"
    return {
        "run_id": run.get("id"),
        "status": run.get("status"),
        "intent": run.get("intent"),
        "policy_decision": run.get("policy_decision"),
        "guardrails": run.get("guardrails"),
        "tool_calls": [
            {
                "tool": call.get("tool"),
                "decision": (call.get("decision") or {}).get("decision"),
                "reason": (call.get("decision") or {}).get("reason"),
            }
            for call in run.get("tool_calls") or []
        ],
        "approval_id": run.get("id") if pending else None,
        "draft_reply": reply.get("body"),
        "reply_subject": reply.get("subject"),
        "refund": run.get("refund"),
        "ticket": run.get("ticket"),
        "execution_backend": aws_bridge.LOCAL_BACKEND,
    }


def run_email_workflow(
    scenario_id: str | None = None,
    sender: str | None = None,
    subject: str | None = None,
    body: str | None = None,
    from_name: str = "",
) -> dict[str, Any]:
    ensure_db()
    if scenario_id:
        email = _preset_by_id(scenario_id)
        if sender:
            email["from_email"] = sender
        if subject:
            email["subject"] = subject
        if body:
            email["body"] = body
    else:
        if not sender or not subject or not body:
            raise ValueError("Provide scenario_id or sender, subject, and body")
        email = {
            "from_email": sender,
            "from_name": from_name,
            "subject": subject,
            "body": body,
        }
    if aws_bridge.should_use_aws_workflow():
        return aws_bridge.run_email_workflow(email)
    with db_session() as conn:
        run = StudioRuntime(conn).run_email(email)
    return _summarize_run(run)


def list_approvals(status: str = "pending") -> list[dict[str, Any]]:
    if aws_bridge.should_use_aws_approvals():
        return aws_bridge.list_approvals(status=status)
    ensure_db()
    wanted = (status or "pending").lower()
    with db_session() as conn:
        runs = StudioRuntime(conn).list_runs()
    items: list[dict[str, Any]] = []
    for run in runs:
        approval = run.get("approval") or {}
        is_pending = run.get("status") == "pending_approval"
        is_decided = run.get("status") in {"approved", "rejected"} or bool(approval.get("required"))
        if wanted == "pending" and not is_pending:
            continue
        if wanted == "all" and not (is_pending or is_decided):
            continue
        if wanted not in {"pending", "all"} and run.get("status") != wanted:
            continue
        email = run.get("email") or {}
        items.append(
            {
                "approval_id": run.get("id"),
                "status": run.get("status"),
                "policy_decision": run.get("policy_decision"),
                "subject": email.get("subject"),
                "from_email": email.get("from_email"),
                "amount": (run.get("refund") or {}).get("amount"),
                "created_at": run.get("created_at"),
                "execution_backend": aws_bridge.LOCAL_BACKEND,
            }
        )
    return items


def decide_approval(approval_id: str, decision: str, note: str | None = None) -> dict[str, Any]:
    if aws_bridge.current_mode() == "aws" and aws_bridge.approvals_table_name():
        return aws_bridge.decide_approval(approval_id=approval_id, decision=decision, note=note)
    ensure_db()
    choice = (decision or "").strip().lower()
    if choice not in {"approve", "reject"}:
        raise ValueError("decision must be 'approve' or 'reject'")
    with db_session() as conn:
        runtime = StudioRuntime(conn)
        run = runtime.get_run(approval_id)
        if not run:
            raise ValueError(f"Unknown approval_id: {approval_id}")
        if run.get("status") != "pending_approval":
            raise ValueError(f"Approval {approval_id} is not pending")
        if note:
            run["approval_note"] = note
            runtime._persist_run(run)
        result = runtime.approve(approval_id) if choice == "approve" else runtime.reject(approval_id)
        if note:
            result["approval_note"] = note
            runtime._persist_run(result)
    summary = _summarize_run(result)
    summary["decision"] = choice
    summary["note"] = note
    summary["execution_backend"] = aws_bridge.LOCAL_BACKEND
    return summary


def test_cedar_policy(action: str, amount: float, role: str) -> dict[str, Any]:
    ensure_db()
    tool = (action or "").strip()
    tier = (role or "").strip()
    fixture = ROLE_FIXTURES.get(tier.lower())
    if not fixture:
        raise ValueError("role must be VIP, Enterprise, or Standard")
    arguments: dict[str, Any] = {
        "invoice_id": fixture["invoice_id"],
        "amount": float(amount),
        "reason": "mcp policy tester",
        "email": fixture["email"],
        "customer_id": fixture["customer_id"],
    }
    if tool == "lookup_customer":
        arguments = {"email": fixture["email"]}
    elif tool == "get_customer_invoices":
        arguments = {"customer_id": fixture["customer_id"]}
    elif tool == "create_support_ticket":
        arguments = {
            "customer_id": fixture["customer_id"],
            "priority": "P1",
            "summary": "mcp policy tester",
        }
    elif tool == "draft_customer_reply":
        arguments = {
            "customer_email": fixture["email"],
            "subject": "Policy tester",
            "body": "Policy tester draft",
        }
    with db_session() as conn:
        runtime = StudioRuntime(conn)
        decision = runtime.gateway.test_policy(conn, tool, arguments)
    payload = decision.to_dict()
    payload.update({"action": tool, "amount": float(amount), "role": tier})
    return payload


def run_evals() -> dict[str, Any]:
    from evals_bridge import run_golden_evals

    report = run_golden_evals()
    return {
        "policy_compliance": report.get("policy_compliance"),
        "quality": report.get("quality"),
        "tool_call_accuracy": report.get("tool_call_accuracy"),
        "passed": report.get("passed"),
        "cases": report.get("cases"),
        "results": report.get("results"),
    }
