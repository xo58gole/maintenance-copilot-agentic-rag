"""Measure tool-choice accuracy and latency for each candidate local model.

This exists because the obvious choice was the wrong one. A 4B reasoning model
looks like the better pick for multi-tool selection, and on a CPU it is not: it
spends its token budget thinking out loud and never emits the call. Rather than
assert that in the README, this script measures it.

Four questions, one per tool, at temperature 0. It calls Ollama directly rather
than going through the agent, so it measures the model's tool choice and nothing
else. Writes eval/model_comparison.json.

Usage:  python scripts/compare_models.py [--models llama3.2:3b,qwen3:4b] [--num-predict 500]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

from maintenance_copilot.agent import SYSTEM
from maintenance_copilot.api import build_tools, _open_db
from maintenance_copilot.config import load_settings
from maintenance_copilot.retrieval import Retriever

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "eval" / "model_comparison.json"

CASES = [
    ("risk", "Why is engine 31 at high risk?", "predict_rul"),
    ("count", "How many cycles has engine 31 run?", "query_sensors"),
    ("procedure", "What does the manual say about blending compressor blade damage?", "search_manuals"),
    ("ticket", "Raise a high priority ticket for engine 31 to inspect the hot section.", "draft_ticket"),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default="llama3.2:3b,qwen3:4b")
    parser.add_argument("--num-predict", type=int, default=500)
    args = parser.parse_args()

    settings = load_settings()
    write_conn, read_conn = _open_db(settings)
    retriever = Retriever.from_files(settings)
    schemas = [t.schema for t in build_tools(settings, None, read_conn, write_conn, retriever)]

    report: dict = {"num_predict": args.num_predict, "cases": [c[0] for c in CASES], "models": {}}
    with httpx.Client(base_url=settings.ollama_url, timeout=1800.0) as http:
        for model in [m.strip() for m in args.models.split(",") if m.strip()]:
            print(f"\n=== {model}")
            rows, total, correct = [], 0.0, 0
            for label, question, expected in CASES:
                body = {
                    "model": model,
                    "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}],
                    "tools": schemas,
                    "stream": False,
                    "options": {"temperature": 0, "num_predict": args.num_predict},
                }
                start = time.monotonic()
                try:
                    data = http.post("/api/chat", json=body).raise_for_status().json()
                except Exception as exc:
                    print(f"  {label:<11} ERROR {type(exc).__name__}")
                    rows.append({"case": label, "error": type(exc).__name__})
                    continue
                seconds = time.monotonic() - start
                calls = (data.get("message", {}) or {}).get("tool_calls") or []
                got = calls[0]["function"]["name"] if calls else None
                hit = got == expected
                total += seconds
                correct += hit
                rows.append({
                    "case": label, "expected": expected, "got": got, "correct": hit,
                    "seconds": round(seconds, 1), "gen_tokens": data.get("eval_count"),
                })
                print(f"  {label:<11} {seconds:6.1f}s gen={str(data.get('eval_count')):<5} "
                      f"got={got} {'OK' if hit else 'MISS'}")
            report["models"][model] = {
                "correct": correct,
                "of": len(CASES),
                "accuracy": round(correct / len(CASES), 3),
                "total_seconds": round(total, 1),
                "mean_seconds": round(total / max(len(CASES), 1), 1),
                "cases": rows,
            }
            print(f"  -> {correct}/{len(CASES)} correct, {total:.0f}s total")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
