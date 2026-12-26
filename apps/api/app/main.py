from __future__ import annotations

import io
import json
import zipfile
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .config import repo_root, settings
from .db import db_session, get_state, init_db, set_state
from .guardrails import GuardrailConfig
from .mcp_tools import TOOL_SCHEMAS
from .policy import load_default_policies, parse_policies
from .presets import DEFAULT_WORKFLOW, PRESET_EMAILS, WORKFLOW_TEMPLATES
from .workflow import StudioRuntime

app = FastAPI(title="AgentCore Studio", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class EmailIn(BaseModel):
    from_email: str
    from_name: str = ""
    subject: str
    body: str
    preset_id: str | None = None


class PolicyUpdate(BaseModel):
    source: str


class PolicyTestIn(BaseModel):
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    scopes: list[str] | None = None
    approval_granted: bool = False
    prompt_injection: bool = False
    pii_export: bool = False


class GuardrailUpdate(BaseModel):
    pii_redaction: bool = True
    prompt_injection_shield: bool = True
    denied_topics: bool = True


class WorkflowUpdate(BaseModel):
    workflow: dict[str, Any]


@app.on_event("startup")
def _startup() -> None:
    init_db()
    with db_session() as conn:
        if get_state(conn, "policies") is None:
            set_state(conn, "policies", load_default_policies())
        if get_state(conn, "guardrails") is None:
            set_state(conn, "guardrails", GuardrailConfig().to_dict())
        if get_state(conn, "workflow") is None:
            set_state(conn, "workflow", DEFAULT_WORKFLOW)


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "mode": settings.mode, "service": "agentcore-studio"}


@app.get("/api/presets")
def presets() -> dict[str, Any]:
    return {"presets": PRESET_EMAILS}


@app.get("/api/tools")
def tools() -> dict[str, Any]:
    return {"tools": TOOL_SCHEMAS}


@app.get("/api/customers")
def customers() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, email, name, company, tier FROM customers ORDER BY name"
        ).fetchall()
        return {"customers": [dict(r) for r in rows]}


@app.get("/api/audit")
def audit_log() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, ts, actor, action, decision, detail FROM audit_log ORDER BY id DESC LIMIT 100"
        ).fetchall()
        return {"entries": [dict(r) for r in rows]}


@app.post("/api/runs")
def create_run(payload: EmailIn) -> dict[str, Any]:
    with db_session() as conn:
        runtime = StudioRuntime(conn)
        return runtime.run_email(payload.model_dump())


@app.get("/api/runs")
def list_runs() -> dict[str, Any]:
    with db_session() as conn:
        return {"runs": StudioRuntime(conn).list_runs()}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    with db_session() as conn:
        run = StudioRuntime(conn).get_run(run_id)
        if not run:
            raise HTTPException(404, "run not found")
        return run


@app.post("/api/runs/{run_id}/approve")
def approve_run(run_id: str) -> dict[str, Any]:
    with db_session() as conn:
        try:
            return StudioRuntime(conn).approve(run_id)
        except KeyError as exc:
            raise HTTPException(404, "run not found") from exc


@app.post("/api/runs/{run_id}/reject")
def reject_run(run_id: str) -> dict[str, Any]:
    with db_session() as conn:
        try:
            return StudioRuntime(conn).reject(run_id)
        except KeyError as exc:
            raise HTTPException(404, "run not found") from exc


@app.get("/api/policies")
def get_policies() -> dict[str, Any]:
    with db_session() as conn:
        source = get_state(conn, "policies", load_default_policies())
        parsed = parse_policies(source)
        return {
            "source": source,
            "policies": [
                {"id": p.policy_id, "effect": p.effect, "advice": p.advice, "action": p.action}
                for p in parsed
            ],
        }


@app.put("/api/policies")
def put_policies(payload: PolicyUpdate) -> dict[str, Any]:
    try:
        parse_policies(payload.source)
    except Exception as exc:
        raise HTTPException(400, f"invalid cedar: {exc}") from exc
    with db_session() as conn:
        set_state(conn, "policies", payload.source)
    return get_policies()


@app.post("/api/policies/test")
def test_policy(payload: PolicyTestIn) -> dict[str, Any]:
    with db_session() as conn:
        runtime = StudioRuntime(conn)
        decision = runtime.gateway.test_policy(
            conn,
            payload.tool,
            payload.arguments,
            {
                "prompt_injection": payload.prompt_injection,
                "pii_export": payload.pii_export,
            },
            approval_granted=payload.approval_granted,
            scopes=payload.scopes,
        )
        return decision.to_dict()


@app.get("/api/guardrails")
def get_guardrails() -> dict[str, Any]:
    with db_session() as conn:
        return GuardrailConfig.from_dict(get_state(conn, "guardrails", None)).to_dict()


@app.put("/api/guardrails")
def put_guardrails(payload: GuardrailUpdate) -> dict[str, Any]:
    with db_session() as conn:
        set_state(conn, "guardrails", payload.model_dump())
        return payload.model_dump()


@app.get("/api/workflows")
def get_workflows() -> dict[str, Any]:
    with db_session() as conn:
        current = get_state(conn, "workflow", DEFAULT_WORKFLOW)
        return {"workflow": current, "templates": WORKFLOW_TEMPLATES}


@app.put("/api/workflows")
def put_workflow(payload: WorkflowUpdate) -> dict[str, Any]:
    with db_session() as conn:
        set_state(conn, "workflow", payload.workflow)
        return {"workflow": payload.workflow}


@app.get("/api/workflows/export")
def export_workflow(fmt: str = "json") -> Any:
    with db_session() as conn:
        workflow = get_state(conn, "workflow", DEFAULT_WORKFLOW)
    if fmt == "yaml":
        return {"format": "yaml", "content": yaml.safe_dump(workflow, sort_keys=False)}
    return {"format": "json", "content": json.dumps(workflow, indent=2)}


@app.post("/api/evals/run")
def run_evals() -> dict[str, Any]:
    from evals_bridge import run_golden_evals

    return run_golden_evals()


@app.get("/api/evals/latest")
def latest_evals() -> dict[str, Any]:
    with db_session() as conn:
        return get_state(conn, "latest_evals", {"status": "never_run"})


@app.post("/api/benchmark")
def run_benchmark() -> dict[str, Any]:
    from evals_bridge import run_benchmark_suite

    return run_benchmark_suite()


@app.post("/api/publish")
def publish() -> dict[str, Any]:
    with db_session() as conn:
        runtime = StudioRuntime(conn)
        policies = get_state(conn, "policies", load_default_policies())
        try:
            parse_policies(policies)
        except Exception as exc:
            raise HTTPException(400, f"policies invalid: {exc}") from exc
        workflow = runtime.workflow
        if not workflow.get("steps"):
            raise HTTPException(400, "workflow has no steps")
        bundle = {
            "validated": True,
            "workflow": workflow,
            "guardrails": runtime.guardrails.to_dict(),
            "cli": [
                "npm install -g @aws/agentcore",
                "agentcore deploy --target default",
                "cd infra/cdk && npx cdk deploy --require-approval never",
            ],
            "share": {
                "title": "AgentCore Studio showcase",
                "workflow_id": workflow.get("id"),
                "mode": "local-or-aws",
            },
        }
        set_state(conn, "last_publish", bundle)
        return bundle


@app.get("/api/publish/bundle")
def download_bundle() -> StreamingResponse:
    root = repo_root()
    buf = io.BytesIO()
    include = [
        root / "agentcore",
        root / "infra" / "cdk",
        root / "evals" / "golden_dataset.json",
    ]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in include:
            if path.is_file():
                zf.write(path, path.relative_to(root).as_posix())
            elif path.is_dir():
                for file in path.rglob("*"):
                    if file.is_file() and "node_modules" not in file.parts:
                        zf.write(file, file.relative_to(root).as_posix())
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=agentcore-studio-bundle.zip"},
    )


@app.post("/mcp")
def mcp_rpc(payload: dict[str, Any]) -> dict[str, Any]:
    method = payload.get("method")
    req_id = payload.get("id")
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_SCHEMAS}}
    if method == "tools/call":
        params = payload.get("params") or {}
        with db_session() as conn:
            runtime = StudioRuntime(conn)
            result = runtime.gateway.call(
                conn,
                params.get("name"),
                params.get("arguments") or {},
                {},
            )
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2025-03-26",
                "serverInfo": {"name": "agentcore-studio-mock-org", "version": "1.0.0"},
                "capabilities": {"tools": {}},
            },
        }
    raise HTTPException(400, f"unsupported method {method}")


@app.post("/api/reset")
def reset() -> dict[str, Any]:
    init_db(reset=True)
    _startup()
    return {"ok": True}
