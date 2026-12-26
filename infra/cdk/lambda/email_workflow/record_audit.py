"""RecordAuditAndMetrics: emit a structured CloudWatch log line and finish."""

from __future__ import annotations

import json
from typing import Any

from common import merge_state, utcnow


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    record = {
        "event": "agentcore-studio.email-workflow",
        "ts": utcnow(),
        "status": event.get("status"),
        "policyDecision": event.get("policyDecision"),
        "intent": event.get("intent"),
        "approval_id": event.get("approval_id"),
        "from_email": (event.get("email") or {}).get("from_email"),
        "subject": (event.get("email") or {}).get("subject"),
        "refund": event.get("refund"),
        "ticket": event.get("ticket"),
        "guardrail_blocked": (event.get("guardrails") or {}).get("blocked"),
        "runtime_invoked": ((event.get("evaluation") or {}).get("runtime") or {}).get("invoked"),
    }
    print(json.dumps(record, default=str))
    return merge_state(event, audit_metrics=record, step="RecordAuditAndMetrics")
