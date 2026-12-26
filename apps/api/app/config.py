from __future__ import annotations

import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def repo_root() -> Path:
    env = os.environ.get("AGENTCORE_STUDIO_ROOT")
    if env:
        return Path(env).resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "agentcore").is_dir() and (parent / "apps").is_dir():
            return parent
    return here.parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTCORE_", extra="ignore")

    mode: str = "local"
    host: str = "0.0.0.0"
    port: int = 8000
    db_path: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    agent_runtime: str = "deterministic"
    model_id: str = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
    refund_auto_cap: float = 200.0

    @property
    def resolved_db_path(self) -> Path:
        if self.db_path:
            return Path(self.db_path)
        data_dir = repo_root() / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir / "org.db"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


settings = Settings()
