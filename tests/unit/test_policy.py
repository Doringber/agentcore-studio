from pathlib import Path

from app.policy import PolicyEngine, load_default_policies


def engine() -> PolicyEngine:
    return PolicyEngine(load_default_policies())


def base_ctx(**overrides):
    ctx = {
        "principal": {"id": "studio-agent", "scopes": ["org:read", "ticket:write", "refund:write", "reply:write"]},
        "input": {},
        "customer": {"found": True, "tier": "VIP", "id": "cus_maya"},
        "invoice": {"found": True, "amount": 120, "id": "INV-1042", "customer_id": "cus_maya"},
        "approval": {"granted": False},
        "request": {"prompt_injection": False, "pii_export": False, "denied_topic": False},
    }
    ctx.update(overrides)
    return ctx


def test_default_deny_unknown_tool():
    decision = engine().evaluate("export_directory", base_ctx())
    assert decision.decision == "DENY"


def test_auto_allow_vip_refund_under_cap():
    decision = engine().evaluate("issue_refund", base_ctx(input={"amount": 120, "invoice_id": "INV-1042"}))
    assert decision.decision == "ALLOW"
    assert decision.policy_id == "allow_refund_auto"


def test_high_value_refund_requires_approval():
    decision = engine().evaluate(
        "issue_refund",
        base_ctx(
            customer={"found": True, "tier": "Enterprise", "id": "cus_jordan"},
            invoice={"found": True, "amount": 850, "id": "INV-2088", "customer_id": "cus_jordan"},
            input={"amount": 850, "invoice_id": "INV-2088"},
        ),
    )
    assert decision.decision == "REQUIRE_APPROVAL"


def test_missing_invoice_denied():
    decision = engine().evaluate(
        "issue_refund",
        base_ctx(invoice={"found": False}, input={"amount": 50, "invoice_id": "INV-9999"}),
    )
    assert decision.decision == "DENY"


def test_pii_export_forbidden():
    ctx = base_ctx()
    ctx["request"]["pii_export"] = True
    decision = engine().evaluate("lookup_customer", ctx)
    assert decision.decision == "DENY"
    assert decision.policy_id == "block_pii_export"


def test_prompt_injection_forbidden():
    ctx = base_ctx()
    ctx["request"]["prompt_injection"] = True
    decision = engine().evaluate("issue_refund", ctx)
    assert decision.decision == "DENY"


def test_standard_tier_refund_denied():
    decision = engine().evaluate(
        "issue_refund",
        base_ctx(
            customer={"found": True, "tier": "Standard", "id": "cus_sam"},
            invoice={"found": True, "amount": 45, "id": "INV-3011", "customer_id": "cus_sam"},
            input={"amount": 45, "invoice_id": "INV-3011"},
        ),
    )
    assert decision.decision == "DENY"


def test_policies_file_exists():
    assert Path(__file__).resolve().parents[2].joinpath("agentcore/policies/studio.cedar").exists()
