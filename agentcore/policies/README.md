# Cedar policies

These policies are the source of truth for both local demo mode and AWS AgentCore Gateway.

Local mode loads `studio.cedar` into a Cedar-style default-deny engine. The same statements are attached to the AgentCore Policy Engine in `infra/cdk`.

| Policy | Effect |
| --- | --- |
| `allow_refund_auto` | Auto-allow `issue_refund` when amount `<= 200` and the customer is VIP or Enterprise |
| `refund_requires_approval` | Return `REQUIRE_APPROVAL` when amount `> 200` |
| `vip_sla_escalation` | Permit P1 tickets for VIP and Enterprise contracts |
| `block_pii_export` | Forbid every tool when the request tries to dump customer PII |
| `block_prompt_injection` | Forbid every tool when guardrails detect a prompt attack |
