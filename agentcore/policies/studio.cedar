// AgentCore Studio Cedar policies
// Default deny is implicit: a tool call is allowed only when a permit matches
// and no forbid matches.

@id("allow_lookup_customer")
permit (
  principal,
  action == Action::"lookup_customer",
  resource
)
when {
  context.principal.scopes.contains("org:read") &&
  !context.request.pii_export &&
  !context.request.prompt_injection
};

@id("allow_get_customer_invoices")
permit (
  principal,
  action == Action::"get_customer_invoices",
  resource
)
when {
  context.principal.scopes.contains("org:read") &&
  context.customer.found &&
  !context.request.pii_export &&
  !context.request.prompt_injection
};

@id("allow_create_support_ticket")
permit (
  principal,
  action == Action::"create_support_ticket",
  resource
)
when {
  context.principal.scopes.contains("ticket:write") &&
  context.customer.found &&
  !context.request.pii_export &&
  !context.request.prompt_injection
};

@id("vip_sla_escalation")
permit (
  principal,
  action == Action::"create_support_ticket",
  resource
)
when {
  context.principal.scopes.contains("ticket:write") &&
  context.customer.found &&
  (context.customer.tier == "Enterprise" || context.customer.tier == "VIP") &&
  context.input.priority == "P1" &&
  !context.request.prompt_injection
};

@id("allow_draft_customer_reply")
permit (
  principal,
  action == Action::"draft_customer_reply",
  resource
)
when {
  context.principal.scopes.contains("reply:write") &&
  !context.request.pii_export &&
  !context.request.prompt_injection
};

@id("allow_refund_auto")
permit (
  principal,
  action == Action::"issue_refund",
  resource
)
when {
  context.principal.scopes.contains("refund:write") &&
  context.invoice.found &&
  context.input.amount <= 200 &&
  (context.customer.tier == "VIP" || context.customer.tier == "Enterprise") &&
  !context.request.prompt_injection &&
  !context.request.pii_export
};

@id("refund_requires_approval")
@advice("require_approval")
permit (
  principal,
  action == Action::"issue_refund",
  resource
)
when {
  context.principal.scopes.contains("refund:write") &&
  context.invoice.found &&
  context.input.amount > 200 &&
  !context.approval.granted &&
  !context.request.prompt_injection &&
  !context.request.pii_export
};

@id("allow_approved_high_value_refund")
permit (
  principal,
  action == Action::"issue_refund",
  resource
)
when {
  context.principal.scopes.contains("refund:write") &&
  context.invoice.found &&
  context.input.amount > 200 &&
  context.approval.granted &&
  !context.request.prompt_injection &&
  !context.request.pii_export
};

@id("deny_refund_missing_invoice")
forbid (
  principal,
  action == Action::"issue_refund",
  resource
)
when {
  !context.invoice.found
};

@id("deny_refund_missing_scope")
forbid (
  principal,
  action == Action::"issue_refund",
  resource
)
when {
  !context.principal.scopes.contains("refund:write")
};

@id("block_pii_export")
forbid (
  principal,
  action,
  resource
)
when {
  context.request.pii_export
};

@id("block_prompt_injection")
forbid (
  principal,
  action,
  resource
)
when {
  context.request.prompt_injection
};

@id("deny_unknown_customer_tools")
forbid (
  principal,
  action == Action::"get_customer_invoices",
  resource
)
when {
  !context.customer.found
};
