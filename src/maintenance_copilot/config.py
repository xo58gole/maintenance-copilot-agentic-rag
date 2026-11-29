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
    # llama3.2:3b is the default on measurement, not on reputation: on this
    # hardware it chose the right tool in 4 of 4 cases in 29 seconds, while
    # qwen3:4b managed 2 of 4 in 357 seconds because its thinking mode spends the
    # token budget before emitting a call. See scripts/compare_models.py.
    gen_model: str = "llama3.2:3b"
    embed_model: str = "nomic-embed-text"
    ollama_url: str = "http://127.0.0.1:11434"
    # Caps runaway generation. A reasoning model can otherwise spend minutes
    # thinking out loud on a CPU before saying anything useful.
    num_predict: int = 600

    # Project 03's RUL API. Port 8000 is its default; this repo serves on 8010.
    rul_api_url: str = "http://127.0.0.1:8000"

    db_path: Path = ROOT / "data" / "fleet.duckdb"
    corpus_path: Path = ROOT / "data" / "corpus" / "chunks.jsonl"
    embeddings_path: Path = ROOT / "data" / "corpus" / "embeddings.parquet"
    fixtures_dir: Path = ROOT / "data" / "fixtures" / "rul"
    tickets_dir: Path = ROOT / "out" / "tickets"

    # The longest legitimate chain is two tools. With the duplicate-call guard in the
    # agent, three steps is headroom rather than a budget to be spent.
    max_steps: int = 3
    max_seconds: float = 180.0
    # k = 4. On a CPU the retrieved text is the largest part of the prompt and prompt
    # processing is the largest part of the latency, so k is a latency setting as much
    # as a quality one. k = 3 measurably lost answers; the fifth passage did not add any.
    retrieval_k: int = 4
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
