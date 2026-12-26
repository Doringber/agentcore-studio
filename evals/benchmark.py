#!/usr/bin/env python3
from __future__ import annotations

import json
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps" / "api"
for path in (str(ROOT), str(API)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.config import settings  # noqa: E402
from app.db import db_session, init_db  # noqa: E402
from app.presets import PRESET_EMAILS  # noqa: E402
from app.workflow import StudioRuntime  # noqa: E402


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * pct
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    weight = rank - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def run_benchmark_suite(iterations: int = 8) -> dict[str, Any]:
    original_db = settings.db_path
    tmp = tempfile.TemporaryDirectory()
    db_path = Path(tmp.name) / "bench.db"
    settings.db_path = str(db_path)
    try:
        init_db(db_path, reset=True)
        latencies: list[float] = []
        started = time.perf_counter()
        with db_session(db_path) as conn:
            runtime = StudioRuntime(conn)
            for _ in range(iterations):
                for preset in PRESET_EMAILS:
                    t0 = time.perf_counter()
                    runtime.run_email(preset)
                    latencies.append((time.perf_counter() - t0) * 1000)
        elapsed = time.perf_counter() - started
        report = {
            "runs": len(latencies),
            "elapsed_s": round(elapsed, 3),
            "throughput_rps": round(len(latencies) / elapsed, 2) if elapsed else 0,
            "latency_ms": {
                "p50": round(percentile(latencies, 0.50), 3),
                "p95": round(percentile(latencies, 0.95), 3),
                "p99": round(percentile(latencies, 0.99), 3),
                "mean": round(statistics.mean(latencies), 3),
                "min": round(min(latencies), 3),
                "max": round(max(latencies), 3),
            },
        }
        out_dir = Path(__file__).resolve().parent / "output"
        out_dir.mkdir(exist_ok=True)
        (out_dir / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        settings.db_path = original_db
        tmp.cleanup()


def main() -> int:
    report = run_benchmark_suite()
    lat = report["latency_ms"]
    print(
        f"runs={report['runs']} rps={report['throughput_rps']} "
        f"p50={lat['p50']}ms p95={lat['p95']}ms p99={lat['p99']}ms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
