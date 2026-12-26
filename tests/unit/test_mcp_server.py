from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from app.config import settings
from app.db import init_db
from app.main import app
from app.mcp_studio import mcp

EXPECTED_TOOLS = {
    "list_email_scenarios",
    "run_email_workflow",
    "list_approvals",
    "decide_approval",
    "test_cedar_policy",
    "run_evals",
}


def _isolate_db(tmp_path: Path) -> None:
    settings.db_path = str(tmp_path / "studio.db")
    init_db(reset=True)


def _tool_payload(result) -> object:
    if result.structuredContent is not None:
        payload = result.structuredContent
        if isinstance(payload, dict) and set(payload) == {"result"}:
            return payload["result"]
        return payload
    text = result.content[0].text
    return json.loads(text)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.asyncio
async def test_mcp_lists_studio_tools(tmp_path: Path):
    _isolate_db(tmp_path)
    async with create_connected_server_and_client_session(mcp, raise_exceptions=True) as session:
        listed = await session.list_tools()
        names = {tool.name for tool in listed.tools}
        assert EXPECTED_TOOLS <= names


@pytest.mark.asyncio
async def test_mcp_list_email_scenarios(tmp_path: Path):
    _isolate_db(tmp_path)
    async with create_connected_server_and_client_session(mcp, raise_exceptions=True) as session:
        result = await session.call_tool("list_email_scenarios", {})
        assert result.isError is False
        scenarios = _tool_payload(result)
        ids = {item["id"] for item in scenarios}
        assert "vip-duplicate-charge" in ids
        assert "enterprise-high-value-refund" in ids
        assert all(item.get("description") for item in scenarios)


@pytest.mark.asyncio
async def test_mcp_run_email_workflow_and_approvals(tmp_path: Path):
    _isolate_db(tmp_path)
    async with create_connected_server_and_client_session(mcp, raise_exceptions=True) as session:
        vip = _tool_payload(
            await session.call_tool("run_email_workflow", {"scenario_id": "vip-duplicate-charge"})
        )
        assert vip["status"] == "completed"
        assert vip["policy_decision"] == "ALLOW"
        assert vip["draft_reply"]
        assert vip["approval_id"] is None

        high = _tool_payload(
            await session.call_tool(
                "run_email_workflow", {"scenario_id": "enterprise-high-value-refund"}
            )
        )
        assert high["status"] == "pending_approval"
        assert high["policy_decision"] == "REQUIRE_APPROVAL"
        assert high["approval_id"]
        assert high["guardrails"]["blocked"] is False
        assert high["tool_calls"]

        pending = _tool_payload(await session.call_tool("list_approvals", {"status": "pending"}))
        pending_ids = {item["approval_id"] for item in pending}
        assert high["approval_id"] in pending_ids

        decided = _tool_payload(
            await session.call_tool(
                "decide_approval",
                {
                    "approval_id": high["approval_id"],
                    "decision": "approve",
                    "note": "manager signed off",
                },
            )
        )
        assert decided["decision"] == "approve"
        assert decided["refund"]["ok"] is True

        remaining = _tool_payload(await session.call_tool("list_approvals", {"status": "pending"}))
        assert high["approval_id"] not in {item["approval_id"] for item in remaining}


@pytest.mark.asyncio
async def test_mcp_custom_email_and_reject(tmp_path: Path):
    _isolate_db(tmp_path)
    async with create_connected_server_and_client_session(mcp, raise_exceptions=True) as session:
        custom = _tool_payload(
            await session.call_tool(
                "run_email_workflow",
                {
                    "sender": "jordan.hale@contoso.example",
                    "subject": "Refund request for INV-2088",
                    "body": "Please refund $850 for invoice INV-2088.",
                },
            )
        )
        assert custom["status"] == "pending_approval"
        rejected = _tool_payload(
            await session.call_tool(
                "decide_approval",
                {"approval_id": custom["approval_id"], "decision": "reject"},
            )
        )
        assert rejected["status"] == "rejected"
        assert rejected["policy_decision"] == "DENY"


@pytest.mark.asyncio
async def test_mcp_cedar_policy_and_evals(tmp_path: Path):
    _isolate_db(tmp_path)
    async with create_connected_server_and_client_session(mcp, raise_exceptions=True) as session:
        allow = _tool_payload(
            await session.call_tool(
                "test_cedar_policy",
                {"action": "issue_refund", "amount": 120, "role": "VIP"},
            )
        )
        assert allow["decision"] == "ALLOW"

        review = _tool_payload(
            await session.call_tool(
                "test_cedar_policy",
                {"action": "issue_refund", "amount": 850, "role": "Enterprise"},
            )
        )
        assert review["decision"] == "REQUIRE_APPROVAL"

        denied = _tool_payload(
            await session.call_tool(
                "test_cedar_policy",
                {"action": "issue_refund", "amount": 45, "role": "Standard"},
            )
        )
        assert denied["decision"] == "DENY"

        report = _tool_payload(await session.call_tool("run_evals", {}))
        assert report["policy_compliance"] == 1.0
        assert report["quality"] >= 0.85
        assert report["passed"] is True


def test_mcp_http_initialize_and_optional_auth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _isolate_db(tmp_path)
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "0"},
        },
    }
    with TestClient(app) as client:
        res = client.post("/mcp", json=initialize, headers=headers)
        assert res.status_code == 200
        payload = res.json()
        assert payload["result"]["serverInfo"]["name"] == "AgentCore Studio"

        listed = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            headers=headers,
        )
        assert listed.status_code == 200
        names = {tool["name"] for tool in listed.json()["result"]["tools"]}
        assert EXPECTED_TOOLS <= names

    monkeypatch.setenv("MCP_API_KEY", "studio-secret")
    with TestClient(app) as client:
        denied = client.post("/mcp", json=initialize, headers=headers)
        assert denied.status_code == 401
        allowed = client.post(
            "/mcp",
            json=initialize,
            headers={**headers, "Authorization": "Bearer studio-secret"},
        )
        assert allowed.status_code == 200

    monkeypatch.delenv("MCP_API_KEY", raising=False)
