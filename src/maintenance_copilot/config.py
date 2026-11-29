"""Every tunable value for the copilot.

This is the only module that reads the environment. Anything else that needs a
model name, a path or a limit takes a ``Settings`` instance. Each field can be
overridden by an ``MC_``-prefixed environment variable, which is how the run
scripts and the tests point the copilot at different models and databases.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    # Models. qwen3:4b is the default because it chooses between four tools far
    # more reliably than llama3.2:3b, which stays supported as the small fallback.
    gen_model: str = "qwen3:4b"
    embed_model: str = "nomic-embed-text"
    ollama_url: str = "http://127.0.0.1:11434"

    # Project 03's RUL API. Port 8000 is its default; this repo serves on 8010.
    rul_api_url: str = "http://127.0.0.1:8000"

    db_path: Path = ROOT / "data" / "fleet.duckdb"
    corpus_path: Path = ROOT / "data" / "corpus" / "chunks.jsonl"
    embeddings_path: Path = ROOT / "data" / "corpus" / "embeddings.parquet"
    fixtures_dir: Path = ROOT / "data" / "fixtures" / "rul"
    tickets_dir: Path = ROOT / "out" / "tickets"

    max_steps: int = 6
    max_seconds: float = 180.0
    retrieval_k: int = 5
    rrf_k: int = 60
    sql_row_cap: int = 50


def _cast(raw: str, kind: type):
    # Path fields hold a concrete WindowsPath/PosixPath, hence issubclass not `is`.
    if issubclass(kind, Path):
        return Path(raw)
    if kind is bool:
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return kind(raw)


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build settings from defaults, overridden by MC_* environment variables."""
    env = os.environ if env is None else env
    defaults = Settings()
    overrides = {}
    for f in fields(Settings):
        raw = env.get(f"MC_{f.name.upper()}")
        if raw is not None:
            overrides[f.name] = _cast(raw, type(getattr(defaults, f.name)))
    return replace(defaults, **overrides)


settings = load_settings()
