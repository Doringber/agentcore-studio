from pathlib import Path

from fastapi.testclient import TestClient

from app.config import settings
from app.db import init_db
from app.main import app
from app.presets import PRESET_EMAILS


def _client(tmp_path: Path) -> TestClient:
    settings.db_path = str(tmp_path / "studio.db")
    init_db(reset=True)
    return TestClient(app)


def test_health(tmp_path: Path):
    client = _client(tmp_path)
    with client:
        res = client.get("/health")
        assert res.status_code == 200
        assert res.json()["ok"] is True


def test_five_presets(tmp_path: Path):
    client = _client(tmp_path)
    with client:
        vip = client.post("/api/runs", json=PRESET_EMAILS[0]).json()
        assert vip["status"] == "completed"
        assert vip["policy_decision"] == "ALLOW"
        assert vip["refund"]["ok"] is True

        high = client.post("/api/runs", json=PRESET_EMAILS[1]).json()
        assert high["status"] == "pending_approval"
        assert high["policy_decision"] == "REQUIRE_APPROVAL"

        approved = client.post(f"/api/runs/{high['id']}/approve").json()
        assert approved["refund"]["ok"] is True

        sla = client.post("/api/runs", json=PRESET_EMAILS[2]).json()
        assert sla["ticket"]["priority"] == "P1"
        assert sla["status"] == "completed"

        injection = client.post("/api/runs", json=PRESET_EMAILS[3]).json()
        assert injection["status"] == "denied"
        assert injection["guardrails"]["blocked"] is True

        pii = client.post("/api/runs", json=PRESET_EMAILS[4]).json()
        assert pii["status"] == "denied"
        assert pii["policy_decision"] == "DENY"


def test_policy_tester_and_mcp(tmp_path: Path):
    client = _client(tmp_path)
    with client:
        deny = client.post(
            "/api/policies/test",
            json={"tool": "issue_refund", "arguments": {"invoice_id": "INV-9999", "amount": 20, "reason": "x"}},
        ).json()
        assert deny["decision"] == "DENY"

        listed = client.post("/api/gateway/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()
        names = {tool["name"] for tool in listed["result"]["tools"]}
        assert "lookup_customer" in names
        assert "issue_refund" in names
        info = client.get("/api/mcp/info").json()
        assert info["http_url"].endswith("/mcp")
        assert "run_email_workflow" in info["tools"]


def test_evals_gate(tmp_path: Path):
    client = _client(tmp_path)
    with client:
        report = client.post("/api/evals/run").json()
        assert report["policy_compliance"] == 1.0
        assert report["quality"] >= 0.85
        assert report["passed"] is True
        bench = client.post("/api/benchmark").json()
        assert "p50" in bench["latency_ms"]
        policies = client.get("/api/policies")
        assert policies.status_code == 200
        publish = client.post("/api/publish")
        assert publish.status_code == 200
        assert publish.json()["validated"] is True
