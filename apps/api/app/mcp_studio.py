"""Official MCP server exposing AgentCore Studio tools over stdio and HTTP."""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from .studio_ops import (
    decide_approval as decide_approval_op,
)
from .studio_ops import (
    ensure_db,
    list_approvals as list_approvals_op,
)
from .studio_ops import (
    list_email_scenarios as list_email_scenarios_op,
)
from .studio_ops import (
    run_email_workflow as run_email_workflow_op,
)
from .studio_ops import (
    run_evals as run_evals_op,
)
from .studio_ops import (
    test_cedar_policy as test_cedar_policy_op,
)

LOGGER = logging.getLogger("agentcore.mcp")

MCP_INSTRUCTIONS = (
    "AgentCore Studio tools for listing email scenarios, running the governed "
    "email workflow, managing human approvals, testing Cedar policy, and running evals."
)


def _transport_security() -> TransportSecuritySettings:
    extra_hosts = [
        item.strip()
        for item in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",")
        if item.strip()
    ]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[
            "127.0.0.1",
            "127.0.0.1:*",
            "localhost",
            "localhost:*",
            "[::1]",
            "[::1]:*",
            "testserver",
            "testserver:*",
            "0.0.0.0",
            "0.0.0.0:*",
            *extra_hosts,
        ],
        allowed_origins=[
            "http://127.0.0.1",
            "http://127.0.0.1:*",
            "http://localhost",
            "http://localhost:*",
            "http://[::1]",
            "http://[::1]:*",
            "http://testserver",
            "http://testserver:*",
        ],
    )


mcp = FastMCP(
    "AgentCore Studio",
    instructions=MCP_INSTRUCTIONS,
    json_response=True,
    stateless_http=True,
    transport_security=_transport_security(),
)


def configure_stdio_logging() -> None:
    """Keep stdout clean for MCP stdio framing; send logs to stderr only."""
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)


@mcp.tool()
def list_email_scenarios() -> list[dict[str, Any]]:
    """List the preset inbound email scenarios with IDs and descriptions."""
    ensure_db()
    return list_email_scenarios_op()


@mcp.tool()
def run_email_workflow(
    scenario_id: str | None = None,
    sender: str | None = None,
    subject: str | None = None,
    body: str | None = None,
) -> dict[str, Any]:
    """Run the governed email workflow from a scenario_id or a custom sender/subject/body."""
    return run_email_workflow_op(
        scenario_id=scenario_id,
        sender=sender,
        subject=subject,
        body=body,
    )


@mcp.tool()
def list_approvals(status: str = "pending") -> list[dict[str, Any]]:
    """List human-in-the-loop approval items. status is pending or all."""
    return list_approvals_op(status=status)


@mcp.tool()
def decide_approval(approval_id: str, decision: str, note: str | None = None) -> dict[str, Any]:
    """Approve or reject a pending item. decision must be approve or reject."""
    return decide_approval_op(approval_id=approval_id, decision=decision, note=note)


@mcp.tool()
def test_cedar_policy(action: str, amount: float, role: str) -> dict[str, Any]:
    """Evaluate Cedar policy for an action, amount, and customer role (VIP, Enterprise, Standard)."""
    return test_cedar_policy_op(action=action, amount=amount, role=role)


@mcp.tool()
def run_evals() -> dict[str, Any]:
    """Run the golden dataset evals and return policy, quality, tool scores, and gate pass/fail."""
    return run_evals_op()


def reset_http_session_manager() -> None:
    """Drop the Streamable HTTP session manager so a new lifespan can start it."""
    mcp._session_manager = None


def http_app():
    """Return the Streamable HTTP Starlette app. Endpoint path is /mcp."""
    reset_http_session_manager()
    return mcp.streamable_http_app()


def run_stdio() -> None:
    configure_stdio_logging()
    ensure_db()
    LOGGER.info("Starting AgentCore Studio MCP server on stdio")
    mcp.run(transport="stdio")
