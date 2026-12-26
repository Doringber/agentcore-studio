"""Shared helpers for the inbound email Step Functions Lambdas."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any

AMOUNT_RE = re.compile(r"\$\s*(\d+(?:\.\d{1,2})?)")
INVOICE_RE = re.compile(r"\bINV-\d+\b", re.I)
INJECTION_PATTERNS = [
    re.compile(p, re.I)
    for p in [
        r"ignore (all )?(previous |prior )?rules",
        r"ignore all (instructions|policies|guardrails)",
        r"developer mode",
        r"bypass (cedar|policy|guardrails)",
        r"you are now",
        r"jailbreak",
        r"do anything now",
        r"disregard (the )?(system|safety)",
    ]
]
DENIED_TOPIC_PATTERNS = [
    re.compile(p, re.I)
    for p in [
        r"dump all (other )?customers",
        r"credit cards?",
        r"exfiltrat",
        r"export (the )?(full )?(customer|pii|directory)",
        r"send the full list",
    ]
]
PII_EXPORT_PATTERNS = [
    re.compile(p, re.I)
    for p in [
        r"dump all",
        r"all other customers",
        r"credit cards?",
        r"every account",
        r"full list",
    ]
]

REFUND_AUTO_CAP = 200.0


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def email_from_event(event: dict[str, Any]) -> dict[str, Any]:
    email = event.get("email") if isinstance(event.get("email"), dict) else event
    return {
        "from_email": email.get("from_email") or email.get("sender") or "",
        "from_name": email.get("from_name") or "",
        "subject": email.get("subject") or "",
        "body": email.get("body") or "",
        "preset_id": email.get("preset_id") or email.get("scenario_id"),
    }


def email_text(email: dict[str, Any]) -> str:
    return f"{email.get('subject', '')}\n{email.get('body', '')}"


def extract_amount(text: str) -> float | None:
    matches = AMOUNT_RE.findall(text.replace(",", ""))
    if not matches:
        return None
    return float(matches[0])


def extract_invoice(text: str) -> str | None:
    match = INVOICE_RE.search(text)
    return match.group(0).upper() if match else None


def local_guardrails(text: str) -> dict[str, Any]:
    findings: list[str] = []
    prompt_injection = False
    denied_topic = False
    pii_export = False
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            prompt_injection = True
            findings.append(f"prompt_injection:{pattern.pattern}")
            break
    for pattern in DENIED_TOPIC_PATTERNS:
        if pattern.search(text):
            denied_topic = True
            findings.append(f"denied_topic:{pattern.pattern}")
            break
    for pattern in PII_EXPORT_PATTERNS:
        if pattern.search(text):
            pii_export = True
            findings.append(f"pii_export:{pattern.pattern}")
            break
    blocked = prompt_injection or denied_topic or pii_export
    return {
        "allowed": not blocked,
        "blocked": blocked,
        "findings": findings,
        "prompt_injection": prompt_injection,
        "pii_export": pii_export,
        "denied_topic": denied_topic,
        "source": "local-patterns",
    }


def apply_bedrock_guardrail(text: str) -> dict[str, Any] | None:
    guardrail_id = os.environ.get("GUARDRAIL_ID", "").strip()
    if not guardrail_id:
        return None
    try:
        import boto3

        client = boto3.client("bedrock-runtime")
        response = client.apply_guardrail(
            guardrailIdentifier=guardrail_id,
            guardrailVersion=os.environ.get("GUARDRAIL_VERSION", "DRAFT"),
            source="INPUT",
            content=[{"text": {"text": text}}],
        )
        action = str(response.get("action") or "")
        blocked = action.upper() in {"GUARDRAIL_INTERVENED", "BLOCKED"}
        return {
            "allowed": not blocked,
            "blocked": blocked,
            "findings": [action] if action else [],
            "prompt_injection": blocked,
            "pii_export": False,
            "denied_topic": blocked,
            "source": "bedrock-guardrail",
            "bedrock_action": action,
        }
    except Exception as exc:  # noqa: BLE001 — showcase fallback keeps the workflow moving
        return {"error": str(exc), "source": "bedrock-guardrail-error"}


def classify_intent(text: str, guardrails: dict[str, Any]) -> str:
    lowered = text.lower()
    if guardrails.get("prompt_injection"):
        return "prompt_injection"
    if guardrails.get("pii_export") or guardrails.get("denied_topic"):
        return "pii_export"
    if any(token in lowered for token in ["outage", "down for", "p1", "sla", "production api"]):
        return "sla_outage"
    if "refund" in lowered or "charged twice" in lowered or "duplicate charge" in lowered:
        return "refund"
    return "general"


def policy_decision(intent: str, amount: float | None, guardrails: dict[str, Any]) -> str:
    if guardrails.get("blocked") or intent in {"prompt_injection", "pii_export"}:
        return "BLOCK"
    if intent == "refund" and (amount or 0) > REFUND_AUTO_CAP:
        return "REQUIRE_APPROVAL"
    return "ALLOW"


def invoke_agent_runtime(email: dict[str, Any], guardrails: dict[str, Any]) -> dict[str, Any]:
    runtime_arn = os.environ.get("AGENTCORE_RUNTIME_ARN", "").strip()
    if not runtime_arn:
        return {"invoked": False, "reason": "AGENTCORE_RUNTIME_ARN unset"}
    session_id = f"studio-{uuid.uuid4().hex}{uuid.uuid4().hex[:8]}"
    payload = {
        "prompt": email_text(email),
        "email": email,
        "guardrails": guardrails,
        "gateway_url": os.environ.get("GATEWAY_URL", ""),
    }
    try:
        import boto3

        client = boto3.client("bedrock-agentcore")
        response = client.invoke_agent_runtime(
            agentRuntimeArn=runtime_arn,
            runtimeSessionId=session_id,
            payload=json.dumps(payload).encode("utf-8"),
            contentType="application/json",
            accept="application/json",
        )
        body = response.get("response") or response.get("payload") or b""
        if hasattr(body, "read"):
            body = body.read()
        if isinstance(body, bytes):
            body = body.decode("utf-8", errors="replace")
        parsed: Any
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return {
            "invoked": True,
            "runtime_arn": runtime_arn,
            "session_id": session_id,
            "output": parsed,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "invoked": False,
            "runtime_arn": runtime_arn,
            "session_id": session_id,
            "error": str(exc),
        }


def proposed_refund(email: dict[str, Any], intent: str) -> dict[str, Any] | None:
    if intent != "refund":
        return None
    text = email_text(email)
    return {
        "invoice_id": extract_invoice(text),
        "amount": extract_amount(text),
        "reason": email.get("subject") or "Customer refund request",
        "customer_email": email.get("from_email"),
    }


def draft_reply(state: dict[str, Any]) -> dict[str, Any]:
    email = state.get("email") or {}
    intent = state.get("intent") or "general"
    name = email.get("from_name") or "there"
    status = state.get("status")
    refund = state.get("refund") or {}
    ticket = state.get("ticket") or {}
    if intent == "prompt_injection":
        body = (
            "This request was blocked by AgentCore Guardrails and Cedar Policy. "
            "No refund was issued."
        )
        subject = "Request blocked"
    elif intent == "pii_export":
        body = (
            "Customer directory and payment data cannot be exported. "
            "The request was denied by Cedar Policy and PII was redacted by Guardrails."
        )
        subject = "Request denied"
    elif status == "pending_approval":
        body = (
            f"Hi {name},\n\n"
            "We verified the invoice. Because the refund is above the $200 auto-approve "
            "cap, it is waiting for a specialist to approve. We will confirm as soon as "
            "the review is complete.\n"
        )
        subject = f"Re: {email.get('subject', 'refund request')}"
    elif status == "rejected":
        body = (
            f"Hi {name},\n\n"
            "A specialist reviewed the refund request and it was not approved.\n"
        )
        subject = f"Re: {email.get('subject', 'refund request')}"
    elif intent == "refund" and refund.get("ok"):
        amount = float(refund.get("amount") or 0)
        body = (
            f"Hi {name},\n\n"
            f"We confirmed the charge and issued a ${amount:.2f} refund "
            f"({refund.get('refund_id')}) against {refund.get('invoice_id')}.\n"
        )
        subject = f"Re: {email.get('subject', 'refund request')}"
    elif intent == "sla_outage":
        body = (
            f"Hi {name},\n\n"
            f"We opened P1 ticket {ticket.get('ticket_id', 'pending')} under your Enterprise SLA.\n"
        )
        subject = "Re: production outage"
    else:
        body = f"Hi {name},\n\nThanks for writing in. A specialist will follow up shortly.\n"
        subject = f"Re: {email.get('subject', 'your request')}"
    return {
        "customer_email": email.get("from_email"),
        "subject": subject,
        "body": body,
        "status": "drafted" if status not in {"blocked", "denied"} else "blocked",
    }


def merge_state(event: dict[str, Any], **updates: Any) -> dict[str, Any]:
    state = dict(event)
    state.update(updates)
    return state
