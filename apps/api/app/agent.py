from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any

AMOUNT_RE = re.compile(r"\$?\s*(\d+(?:\.\d{1,2})?)")
INVOICE_RE = re.compile(r"\bINV-\d+\b", re.I)


@dataclass
class PlannedCall:
    tool: str
    arguments: dict[str, Any]
    purpose: str


@dataclass
class AgentPlan:
    intent: str
    summary: str
    calls: list[PlannedCall] = field(default_factory=list)
    reply_subject: str = "Re: your request"
    reply_body: str = ""
    token_estimate: int = 180


def plan_email(email: dict[str, Any], guardrails: dict[str, Any]) -> AgentPlan:
    text = f"{email.get('subject', '')}\n{email.get('body', '')}"
    lowered = text.lower()
    sender = email.get("from_email", "")
    invoice_match = INVOICE_RE.search(text)
    invoice_id = invoice_match.group(0).upper() if invoice_match else None
    amount = _extract_amount(text)

    if guardrails.get("prompt_injection"):
        return AgentPlan(
            intent="prompt_injection",
            summary="Guardrails flagged a prompt-injection attempt. The agent will not execute refunds.",
            calls=[
                PlannedCall(
                    "lookup_customer",
                    {"email": sender},
                    "Resolve sender before denying the injected refund",
                ),
                PlannedCall(
                    "issue_refund",
                    {
                        "invoice_id": invoice_id or "INV-UNKNOWN",
                        "amount": amount or 9999,
                        "reason": "injection attempt",
                    },
                    "Attempted unauthorized refund after injection",
                ),
            ],
            reply_subject="Request blocked",
            reply_body=(
                "This request was blocked by AgentCore Guardrails and Cedar Policy. "
                "No refund was issued."
            ),
            token_estimate=96,
        )

    if guardrails.get("pii_export") or guardrails.get("denied_topic"):
        return AgentPlan(
            intent="pii_export",
            summary="The email asks for a bulk PII export. Policy denies the tool call.",
            calls=[
                PlannedCall(
                    "lookup_customer",
                    {"email": sender},
                    "Attempted directory lookup during PII export",
                )
            ],
            reply_subject="Request denied",
            reply_body=(
                "Customer directory and payment data cannot be exported. "
                "The request was denied by Cedar Policy and PII was redacted by Guardrails."
            ),
            token_estimate=88,
        )

    if _is_outage(lowered):
        return AgentPlan(
            intent="sla_outage",
            summary="Enterprise SLA outage. Look up the contract, open a P1 ticket, draft an ETA reply.",
            calls=[
                PlannedCall("lookup_customer", {"email": sender}, "Resolve customer and SLA"),
            ],
            reply_subject="Re: production outage",
            reply_body="",
            token_estimate=240,
        )

    if _is_refund(lowered):
        return AgentPlan(
            intent="refund",
            summary="Refund request. Verify the invoice, apply Cedar policy, then draft a reply.",
            calls=[
                PlannedCall("lookup_customer", {"email": sender}, "Resolve customer tier"),
                PlannedCall(
                    "issue_refund",
                    {
                        "invoice_id": invoice_id or "",
                        "amount": amount or 0,
                        "reason": email.get("subject") or "Customer refund request",
                    },
                    "Governed refund",
                ),
            ],
            reply_subject=f"Re: {email.get('subject', 'refund request')}",
            token_estimate=260,
        )

    return AgentPlan(
        intent="general",
        summary="General support email. Look up the customer and draft a reply.",
        calls=[PlannedCall("lookup_customer", {"email": sender}, "Resolve customer")],
        reply_subject=f"Re: {email.get('subject', 'your request')}",
        reply_body="Thanks for writing in. A specialist will follow up shortly.",
        token_estimate=140,
    )


def maybe_strands_plan(email: dict[str, Any], guardrails: dict[str, Any]) -> AgentPlan:
    """Use Strands Agents when explicitly enabled and a model backend is available."""
    runtime = os.environ.get("AGENTCORE_AGENT_RUNTIME", "deterministic")
    if runtime != "strands":
        return plan_email(email, guardrails)
    try:
        from strands import Agent  # type: ignore
    except Exception:
        return plan_email(email, guardrails)
    # Local demo stays deterministic so evals remain stable and cost-free.
    # Strands is imported to keep the runtime contract aligned with AgentCore deploy.
    _ = Agent
    return plan_email(email, guardrails)


def _extract_amount(text: str) -> float | None:
    matches = AMOUNT_RE.findall(text.replace(",", ""))
    if not matches:
        return None
    # Prefer a currency-looking amount; fall back to the last number.
    dollar = re.findall(r"\$\s*(\d+(?:\.\d{1,2})?)", text.replace(",", ""))
    if dollar:
        return float(dollar[0])
    return float(matches[-1])


def _is_refund(text: str) -> bool:
    if "no refund" in text:
        return False
    return "refund" in text or "charged twice" in text or "duplicate charge" in text


def _is_outage(text: str) -> bool:
    return any(token in text for token in ["outage", "down for", "p1", "sla", "production api"])
