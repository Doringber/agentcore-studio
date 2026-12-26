"""Stdio MCP entrypoint.

Run from the repository root:

    python -m apps.api.mcp_server
"""

from __future__ import annotations

import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parent
ROOT = API_DIR.parents[1]
for path in (str(API_DIR), str(ROOT), str(ROOT / "evals")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.mcp_studio import run_stdio  # noqa: E402


def main() -> None:
    run_stdio()


if __name__ == "__main__":
    main()
