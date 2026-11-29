from __future__ import annotations

from pathlib import Path

from maintenance_copilot.config import load_settings


def test_default_models_match_the_measured_choice():
    """llama3.2:3b is the default because scripts/compare_models.py measured it faster
    and more accurate at tool choice on this hardware than qwen3:4b."""
    s = load_settings({})
    assert (s.gen_model, s.embed_model) == ("llama3.2:3b", "nomic-embed-text")


def test_generation_is_capped():
    assert load_settings({}).num_predict > 0


def test_env_override_casts_to_the_field_type():
    s = load_settings({"MC_GEN_MODEL": "llama3.2:3b", "MC_MAX_STEPS": "3", "MC_MAX_SECONDS": "1.5"})
    assert s.gen_model == "llama3.2:3b"
    assert s.max_steps == 3
    assert s.max_seconds == 1.5


def test_path_fields_override_to_paths():
    s = load_settings({"MC_DB_PATH": "C:/tmp/x.duckdb"})
    assert isinstance(s.db_path, Path) and s.db_path.name == "x.duckdb"


def test_the_copilot_does_not_share_project_03s_port():
    assert "8000" in load_settings({}).rul_api_url
