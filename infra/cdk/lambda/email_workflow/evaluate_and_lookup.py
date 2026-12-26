"""EvaluateAndLookup: AgentCore Runtime / Gateway tools plus Cedar policy."""

from __future__ import annotations

import os
from typing import Any

from common import (
    classify_intent,
    email_from_event,
    email_text,
    extract_amount,
    invoke_agent_runtime,
    merge_state,
    policy_decision,
    proposed_refund,
)


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    email = email_from_event(event)
    guardrails = event.get("guardrails") or {}
    text = email_text(email)
    intent = classify_intent(text, guardrails)
    amount = extract_amount(text)
    decision = policy_decision(intent, amount, guardrails)
    runtime = invoke_agent_runtime(email, guardrails)
    refund = proposed_refund(email, intent)
    evaluation = {
        "intent": intent,
        "amount": amount,
        "policy_decision": decision,
        "runtime": runtime,
        "gateway_url": os.environ.get("GATEWAY_URL", ""),
        "cedar": {
            "engine": "studio_policy",
            "refund_auto_cap": 200,
            "decision": decision,
        },
    }
    status = "blocked" if decision == "BLOCK" else "evaluated"
    return merge_state(
        event,
        email=email,
        intent=intent,
        evaluation=evaluation,
        proposed_refund=refund,
        policyDecision=decision,
        status=status,
        step="EvaluateAndLookup",
    )
