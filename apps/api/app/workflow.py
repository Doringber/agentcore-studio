from __future__ import annotations

import sqlite3
import time
import uuid
from typing import Any

from .agent import maybe_strands_plan
from .db import audit, get_state, set_state, utcnow
from .gateway import LocalGateway
from .guardrails import GuardrailConfig, evaluate_guardrails, redact_pii
from .policy import PolicyEngine, load_default_policies
from .presets import DEFAULT_WORKFLOW
from .tracing import Tracer


class StudioRuntime:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        policies = get_state(conn, "policies", None) or load_default_policies()
        self.engine = PolicyEngine(policies)
        self.gateway = LocalGateway(self.engine)
        self.guardrails = GuardrailConfig.from_dict(get_state(conn, "guardrails", None))
        self.workflow = get_state(conn, "workflow", DEFAULT_WORKFLOW)

    def reload(self) -> None:
        policies = get_state(self.conn, "policies", None) or load_default_policies()
        self.engine = PolicyEngine(policies)
        self.gateway = LocalGateway(self.engine)
        self.guardrails = GuardrailConfig.from_dict(get_state(self.conn, "guardrails", None))
        self.workflow = get_state(self.conn, "workflow", DEFAULT_WORKFLOW)

    def run_email(self, email: dict[str, Any], approval_granted: bool = False) -> dict[str, Any]:
        tracer = Tracer()
        started = time.perf_counter()
        run_id = f"run_{uuid.uuid4().hex[:10]}"
        timeline: list[dict[str, Any]] = []
        tool_calls: list[dict[str, Any]] = []
        policy_decision = "ALLOW"
        status = "completed"

        with tracer.span("workflow.trigger", source="inbound_email"):
            timeline.append(_step("trigger", "Inbound email received", email.get("subject")))

        raw_text = f"{email.get('subject', '')}\n{email.get('body', '')}"
        with tracer.span("workflow.guardrails") as span:
            verdict = evaluate_guardrails(raw_text, self.guardrails)
            span.attributes.update(verdict.to_dict())
            timeline.append(
                _step(
                    "guardrails",
                    "Guardrails evaluated",
                    "blocked" if verdict.blocked else "allowed",
                    verdict.to_dict(),
                )
            )

        with tracer.span("workflow.agent") as span:
            plan = maybe_strands_plan(email, verdict.to_dict())
            span.attributes["intent"] = plan.intent
            span.attributes["tokens"] = plan.token_estimate
            timeline.append(_step("agent", f"Intent: {plan.intent}", plan.summary))

        customer = None
        invoices = None
        ticket = None
        refund = None
        reply = None
        request_flags = {
            "prompt_injection": verdict.prompt_injection,
            "pii_export": verdict.pii_export,
            "denied_topic": verdict.denied_topic,
        }

        for planned in plan.calls:
            arguments = dict(planned.arguments)
            if planned.tool == "get_customer_invoices" and customer and customer.get("id"):
                arguments["customer_id"] = customer["id"]
            if planned.tool == "issue_refund":
                if verdict.blocked:
                    call = self._call_tool(
                        tracer,
                        timeline,
                        tool_calls,
                        "issue_refund",
                        arguments,
                        request_flags,
                        approval_granted,
                        "Cedar Policy evaluates the blocked request",
                    )
                    policy_decision = "DENY"
                    status = "denied"
                    refund = {"ok": False, "status": "DENIED", "reason": call["decision"]["reason"]}
                    continue
                if not (customer and customer.get("found")):
                    policy_decision = "DENY"
                    status = "denied"
                    refund = {"ok": False, "status": "DENIED", "reason": "customer_not_found"}
                    timeline.append(
                        _step("policy", "issue_refund → DENY", "Customer could not be resolved")
                    )
                    continue
                arguments["customer_id"] = customer["id"]
                invoice_call = self._call_tool(
                    tracer,
                    timeline,
                    tool_calls,
                    "get_customer_invoices",
                    {"customer_id": customer["id"]},
                    request_flags,
                    approval_granted,
                    "Load invoices for verification",
                )
                invoices = (invoice_call.get("output") or {}).get("invoices")
                if invoice_call["decision"]["decision"] == "DENY":
                    policy_decision = "DENY"

            call = self._call_tool(
                tracer,
                timeline,
                tool_calls,
                planned.tool,
                arguments,
                request_flags,
                approval_granted,
                planned.purpose,
            )
            if call["decision"]["decision"] == "DENY":
                policy_decision = "DENY"
            elif call["decision"]["decision"] == "REQUIRE_APPROVAL" and policy_decision != "DENY":
                policy_decision = "REQUIRE_APPROVAL"

            output = call.get("output") or {}
            if planned.tool == "lookup_customer":
                customer = output if output.get("found") else {"found": False}
            if planned.tool == "create_support_ticket" and output.get("ticket_id"):
                ticket = output
            if planned.tool == "issue_refund":
                refund = output
                if output.get("status") == "PENDING_APPROVAL":
                    status = "pending_approval"
                    policy_decision = "REQUIRE_APPROVAL"
                elif call["decision"]["decision"] == "DENY":
                    policy_decision = "DENY"
                    status = "denied"

        if plan.intent == "sla_outage" and customer and customer.get("found") and policy_decision != "DENY":
            ticket_call = self._call_tool(
                tracer,
                timeline,
                tool_calls,
                "create_support_ticket",
                {
                    "customer_id": customer["id"],
                    "priority": "P1",
                    "summary": email.get("subject") or "Production outage",
                },
                request_flags,
                approval_granted,
                "Open P1 ticket under SLA",
            )
            ticket = ticket_call.get("output")
            if ticket_call["decision"]["decision"] == "DENY":
                policy_decision = "DENY"

        reply_body = self._compose_reply(plan, customer, refund, ticket, policy_decision, status)
        if policy_decision != "DENY" or plan.intent in {"prompt_injection", "pii_export"}:
            reply_call = self._call_tool(
                tracer,
                timeline,
                tool_calls,
                "draft_customer_reply",
                {
                    "customer_email": email.get("from_email"),
                    "subject": plan.reply_subject,
                    "body": reply_body,
                },
                request_flags,
                approval_granted,
                "Draft customer reply",
            )
            if reply_call["decision"]["decision"] == "ALLOW":
                reply = reply_call.get("output")
            elif plan.intent in {"prompt_injection", "pii_export"}:
                # Drafting a refusal is allowed only when injection/PII flags are off.
                # For blocked requests we still surface the refusal text in the run.
                reply = {
                    "customer_email": email.get("from_email"),
                    "subject": plan.reply_subject,
                    "body": reply_body,
                    "status": "blocked",
                }

        if policy_decision == "DENY":
            status = "denied"
        elif status != "pending_approval":
            status = "completed"

        redacted_reply, _ = redact_pii(reply_body) if self.guardrails.pii_redaction else (reply_body, False)
        duration_ms = round((time.perf_counter() - started) * 1000, 3)
        result = {
            "id": run_id,
            "status": status,
            "created_at": utcnow(),
            "email": email,
            "intent": plan.intent,
            "guardrails": verdict.to_dict(),
            "policy_decision": policy_decision,
            "timeline": timeline,
            "tool_calls": tool_calls,
            "customer": customer,
            "invoices": invoices,
            "ticket": ticket,
            "refund": refund,
            "reply": reply or {"body": redacted_reply, "subject": plan.reply_subject},
            "trace": {
                "trace_id": tracer.trace_id,
                "spans": tracer.export(),
                "duration_ms": duration_ms,
                "token_count": plan.token_estimate,
            },
            "approval": {
                "required": status == "pending_approval",
                "granted": approval_granted,
            },
        }
        self._persist_run(result)
        audit(
            self.conn,
            "studio",
            "run_email",
            policy_decision,
            {"run_id": run_id, "intent": plan.intent, "status": status},
        )
        return result

    def approve(self, run_id: str) -> dict[str, Any]:
        run = self.get_run(run_id)
        if not run:
            raise KeyError(run_id)
        if run["status"] != "pending_approval":
            return run
        email = run["email"]
        follow = self.run_email(email, approval_granted=True)
        follow["parent_run_id"] = run_id
        run["status"] = "approved"
        run["approval"] = {"required": True, "granted": True, "follow_up_run_id": follow["id"]}
        self._persist_run(run)
        return follow

    def reject(self, run_id: str) -> dict[str, Any]:
        run = self.get_run(run_id)
        if not run:
            raise KeyError(run_id)
        run["status"] = "rejected"
        run["approval"] = {"required": True, "granted": False}
        run["policy_decision"] = "DENY"
        self._persist_run(run)
        audit(self.conn, "human", "reject_refund", "DENY", {"run_id": run_id})
        return run

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        runs = get_state(self.conn, "runs", {})
        return runs.get(run_id)

    def list_runs(self) -> list[dict[str, Any]]:
        runs = get_state(self.conn, "runs", {})
        return sorted(runs.values(), key=lambda item: item.get("created_at", ""), reverse=True)

    def _call_tool(
        self,
        tracer: Tracer,
        timeline: list[dict[str, Any]],
        tool_calls: list[dict[str, Any]],
        tool: str,
        arguments: dict[str, Any],
        request_flags: dict[str, Any],
        approval_granted: bool,
        purpose: str,
    ) -> dict[str, Any]:
        with tracer.span(f"gateway.{tool}", tool=tool) as span:
            call = self.gateway.call(
                self.conn, tool, arguments, request_flags, approval_granted=approval_granted
            )
            span.attributes["decision"] = call["decision"]["decision"]
            tool_calls.append(call)
            timeline.append(
                _step("gateway", f"{tool} → {call['decision']['decision']}", purpose, call)
            )
            return call

    def _compose_reply(
        self,
        plan: Any,
        customer: dict[str, Any] | None,
        refund: dict[str, Any] | None,
        ticket: dict[str, Any] | None,
        policy_decision: str,
        status: str,
    ) -> str:
        if plan.intent == "prompt_injection":
            return plan.reply_body
        if plan.intent == "pii_export":
            return plan.reply_body
        name = (customer or {}).get("name", "there")
        if plan.intent == "refund":
            if status == "pending_approval" or (refund or {}).get("status") == "PENDING_APPROVAL":
                return (
                    f"Hi {name},\n\n"
                    "We verified the invoice. Because the refund is above the $200 auto-approve "
                    "cap, it is waiting for a specialist to approve. We will confirm as soon as "
                    "the review is complete.\n"
                )
            if (refund or {}).get("ok"):
                return (
                    f"Hi {name},\n\n"
                    f"We confirmed the duplicate charge and issued a ${refund['amount']:.2f} refund "
                    f"({refund['refund_id']}) against {refund['invoice_id']}. "
                    "You should see it on the original payment method shortly.\n\n"
                    "Warm regards,\nAgentCore Studio Support"
                )
            return (
                f"Hi {name},\n\n"
                "We could not complete this refund automatically. A specialist will review the invoice.\n"
            )
        if plan.intent == "sla_outage":
            sla = ((customer or {}).get("contract") or {}).get("sla_response_minutes", 15)
            ticket_id = (ticket or {}).get("ticket_id", "pending")
            return (
                f"Hi {name},\n\n"
                f"We opened P1 ticket {ticket_id} under your Enterprise SLA. "
                f"Target first response is {sla} minutes. Engineering is investigating now.\n"
            )
        return plan.reply_body or f"Hi {name},\n\nThanks for writing in.\n"

    def _persist_run(self, run: dict[str, Any]) -> None:
        runs = get_state(self.conn, "runs", {})
        runs[run["id"]] = run
        set_state(self.conn, "runs", runs)


def _step(kind: str, title: str, detail: str | None = None, payload: Any = None) -> dict[str, Any]:
    return {"kind": kind, "title": title, "detail": detail, "payload": payload}
