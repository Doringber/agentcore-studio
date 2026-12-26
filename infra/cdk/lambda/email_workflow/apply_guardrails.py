"""ApplyGuardrails: Bedrock Guardrail plus local input-safety checks."""

from __future__ import annotations

from typing import Any

from common import (
    apply_bedrock_guardrail,
    email_from_event,
    email_text,
    local_guardrails,
    merge_state,
)


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    email = email_from_event(event)
    text = email_text(email)
    local = local_guardrails(text)
    bedrock = apply_bedrock_guardrail(text)
    guardrails = dict(local)
    if bedrock and bedrock.get("source") == "bedrock-guardrail":
        guardrails["bedrock"] = bedrock
        if bedrock.get("blocked"):
            guardrails["blocked"] = True
            guardrails["allowed"] = False
            guardrails["findings"] = list(guardrails.get("findings") or []) + list(
                bedrock.get("findings") or []
            )
        guardrails["source"] = "bedrock-guardrail+local-patterns"
    elif bedrock:
        guardrails["bedrock"] = bedrock

    policy = "BLOCK" if guardrails.get("blocked") else None
    return merge_state(
        event,
        email=email,
        guardrails=guardrails,
        policyDecision=policy,
        step="ApplyGuardrails",
    )
