"""RejectBlockedEmail: terminal audit record for Guardrails / Cedar BLOCK."""

from __future__ import annotations

from typing import Any

from common import draft_reply, merge_state, utcnow


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    state = merge_state(
        event,
        status="blocked",
        policyDecision="BLOCK",
        refund={"ok": False, "status": "DENIED", "reason": "blocked_by_guardrails_or_policy"},
        step="RejectBlockedEmail",
        completed_at=utcnow(),
        audit={
            "action": "reject_blocked_email",
            "decision": "BLOCK",
            "findings": (event.get("guardrails") or {}).get("findings") or [],
        },
    )
    state["reply"] = draft_reply(state)
    return state
