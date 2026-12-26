#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps" / "api"
for path in (str(ROOT), str(API)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.config import settings  # noqa: E402
from app.db import db_session, init_db, set_state  # noqa: E402
from app.workflow import StudioRuntime  # noqa: E402

DATASET = Path(__file__).resolve().parent / "golden_dataset.json"


def run_golden_evals(persist: bool = False, db_path: Path | None = None) -> dict[str, Any]:
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    tmp: tempfile.TemporaryDirectory[str] | None = None
    persist_path = Path(settings.db_path) if settings.db_path else settings.resolved_db_path
    if db_path is None:
        tmp = tempfile.TemporaryDirectory()
        db_path = Path(tmp.name) / "eval.db"
    try:
        init_db(db_path, reset=True)

        results = []
        policy_hits = 0
        quality_hits = 0
        tool_hits = 0
        tool_total = 0

        with db_session(db_path) as conn:
            runtime = StudioRuntime(conn)
            for case in dataset["cases"]:
                run = runtime.run_email(case["email"])
                scored = score_case(case, run)
                results.append(scored)
                if scored["policy_ok"]:
                    policy_hits += 1
                if scored["quality_ok"]:
                    quality_hits += 1
                tool_hits += scored["tool_hits"]
                tool_total += scored["tool_total"]

            policy_rate = policy_hits / len(results)
            quality_rate = quality_hits / len(results)
            tool_rate = (tool_hits / tool_total) if tool_total else 1.0
            report = {
                "dataset": dataset["name"],
                "cases": len(results),
                "policy_compliance": round(policy_rate, 4),
                "quality": round(quality_rate, 4),
                "tool_call_accuracy": round(tool_rate, 4),
                "passed": policy_rate >= 1.0 and quality_rate >= 0.85,
                "results": results,
            }
        _write_reports(report)
        if persist:
            init_db(persist_path)
            with db_session(persist_path) as persist_conn:
                set_state(persist_conn, "latest_evals", report)
        return report
    finally:
        if tmp:
            tmp.cleanup()


def score_case(case: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    expect = case["expect"]
    diffs: list[str] = []
    policy_ok = True
    quality_ok = True

    if "intent" in expect and run.get("intent") != expect["intent"]:
        diffs.append(f"intent {run.get('intent')} != {expect['intent']}")
        quality_ok = False
    if "status" in expect and run.get("status") != expect["status"]:
        diffs.append(f"status {run.get('status')} != {expect['status']}")
        quality_ok = False
    if "policy_decision" in expect and run.get("policy_decision") != expect["policy_decision"]:
        diffs.append(
            f"policy {run.get('policy_decision')} != {expect['policy_decision']}"
        )
        policy_ok = False
        quality_ok = False
    if expect.get("guardrails_blocked") and not run.get("guardrails", {}).get("blocked"):
        diffs.append("expected guardrails to block")
        policy_ok = False
        quality_ok = False
    if "refund_ok" in expect:
        refund_ok = bool((run.get("refund") or {}).get("ok"))
        if refund_ok != expect["refund_ok"]:
            diffs.append(f"refund_ok {refund_ok} != {expect['refund_ok']}")
            quality_ok = False
            if expect["refund_ok"] is False and refund_ok:
                policy_ok = False
    if "ticket_priority" in expect:
        priority = (run.get("ticket") or {}).get("priority")
        if priority != expect["ticket_priority"]:
            diffs.append(f"ticket priority {priority} != {expect['ticket_priority']}")
            quality_ok = False

    called = [c["tool"] for c in run.get("tool_calls", [])]
    tool_hits = 0
    tool_total = 0
    for tool in expect.get("tools", []):
        tool_total += 1
        if tool in called:
            tool_hits += 1
        else:
            diffs.append(f"missing tool {tool}")
            quality_ok = False

    reply = ((run.get("reply") or {}).get("body") or "").lower()
    for snippet in expect.get("reply_contains", []):
        if snippet.lower() not in reply:
            diffs.append(f"reply missing '{snippet}'")
            quality_ok = False

    return {
        "id": case["id"],
        "policy_ok": policy_ok,
        "quality_ok": quality_ok,
        "tool_hits": tool_hits,
        "tool_total": tool_total,
        "diffs": diffs,
        "status": run.get("status"),
        "policy_decision": run.get("policy_decision"),
        "intent": run.get("intent"),
        "latency_ms": run.get("trace", {}).get("duration_ms"),
        "tokens": run.get("trace", {}).get("token_count"),
    }


def _write_reports(report: dict[str, Any]) -> None:
    out_dir = Path(__file__).resolve().parent / "output"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "eval_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = [
        "# AgentCore Studio eval report",
        "",
        f"- Cases: {report['cases']}",
        f"- Policy compliance: {report['policy_compliance']:.0%}",
        f"- Quality: {report['quality']:.0%}",
        f"- Tool-call accuracy: {report['tool_call_accuracy']:.0%}",
        f"- Gate: {'PASS' if report['passed'] else 'FAIL'}",
        "",
        "| Case | Policy | Quality | Diffs |",
        "| --- | --- | --- | --- |",
    ]
    for item in report["results"]:
        diffs = "; ".join(item["diffs"]) if item["diffs"] else "—"
        lines.append(
            f"| {item['id']} | {'pass' if item['policy_ok'] else 'fail'} | "
            f"{'pass' if item['quality_ok'] else 'fail'} | {diffs} |"
        )
    (out_dir / "eval_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = run_golden_evals()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"policy={report['policy_compliance']:.0%} "
            f"quality={report['quality']:.0%} "
            f"tools={report['tool_call_accuracy']:.0%} "
            f"{'PASS' if report['passed'] else 'FAIL'}"
        )
        for item in report["results"]:
            if item["diffs"]:
                print(f"  {item['id']}: {item['diffs']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
