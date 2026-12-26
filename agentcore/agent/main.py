"""Deployable AgentCore Runtime entrypoint (Strands Agents + ASGI)."""

from __future__ import annotations

import os
from functools import lru_cache

SYSTEM_PROMPT = """You are the AgentCore Studio support agent.
Use MCP tools behind AgentCore Gateway only:
lookup_customer, get_customer_invoices, create_support_ticket, issue_refund, draft_customer_reply.
Never export PII. Never bypass Cedar policy. Refunds above $200 require human approval.
"""


def _load_model():
    model_id = os.environ.get("MODEL_ID", "us.anthropic.claude-sonnet-4-5-20250929-v1:0")
    try:
        from strands.models import BedrockModel

        return BedrockModel(model_id=model_id)
    except Exception:
        return None


@lru_cache(maxsize=32)
def _agent():
    from strands import Agent

    model = _load_model()
    kwargs = {"system_prompt": SYSTEM_PROMPT, "tools": []}
    if model is not None:
        kwargs["model"] = model
    return Agent(**kwargs)


def create_app():
    from bedrock_agentcore.runtime import BedrockAgentCoreApp

    app = BedrockAgentCoreApp()

    @app.entrypoint
    async def invoke(payload, context):
        prompt = ""
        if isinstance(payload, dict):
            prompt = str(payload.get("prompt") or payload.get("body") or "")
        agent = _agent()
        result = agent(prompt)
        yield {"output": str(result)}

    return app


app = None
try:
    app = create_app()
except Exception:
    # Local clone without AgentCore SDK still keeps the module importable.
    app = None


if __name__ == "__main__":
    if app is None:
        raise SystemExit("Install bedrock-agentcore and strands-agents to run the runtime.")
    app.run()
