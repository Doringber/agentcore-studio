from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API = Path(__file__).resolve().parent
for path in (str(ROOT), str(API), str(ROOT / "evals")):
    if path not in sys.path:
        sys.path.insert(0, path)

from run_evals import run_golden_evals as _run_golden  # noqa: E402
from benchmark import run_benchmark_suite as _run_bench  # noqa: E402


def run_golden_evals() -> dict:
    return _run_golden(persist=True)


def run_benchmark_suite() -> dict:
    return _run_bench()
