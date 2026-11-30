"""Generate docs/data.js for the GitHub Pages showcase.

Nothing on that page is hand-typed. Every figure comes from eval/results.json,
data/corpus/build_stats.json or the corpus itself, so the page cannot drift away
from the last evaluation run.

Usage:  python scripts/build_site_data.py [--results eval/results.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from maintenance_copilot.config import settings
from maintenance_copilot.corpus import load_chunks

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "data.js"
DEMO_ID = "x01"  # the worked engine-31 question


def citation_source(citation: str) -> str:
    text = re.sub(r"^\[\d+\]\s*", "", citation)
    if text.startswith("[SYNTHETIC]"):
        return "Synthetic work instruction"
    if text.startswith("FAA-"):
        return "FAA handbook"
    if text.startswith("SQL:"):
        return "SQL query"
    if text.startswith("RUL API"):
        return "RUL model API"
    if text.lower().startswith("drafted ticket"):
        return "Drafted ticket"
    # The SQL tool citing its own refusal: it found no column for the quantity asked
    # about, or the statement selected a sensor the question never mentioned.
    if text.startswith("query_sensors:"):
        return "Query declined"
    return "Other"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default=str(ROOT / "eval" / "results.json"))
    # The page carries both splits. The dev split is the headline because no fix was ever
    # tuned against it; the held-out split was re-run three times while fixing what its
    # first two runs exposed, so it is shown as the second number with that said plainly.
    parser.add_argument("--also", default=None, help="a second results file to show alongside")
    args = parser.parse_args()

    results_path = Path(args.results)
    if not results_path.exists():
        print(f"ERROR   {results_path} missing. Run: python -m eval.run --split held_out")
        return 1
    payload = json.loads(results_path.read_text(encoding="utf-8"))
    rows = payload["results"]
    summary = payload["summary"]

    chunks = load_chunks(settings.corpus_path)
    stats_path = ROOT / "data" / "corpus" / "build_stats.json"
    build_stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.exists() else {}
    manifest_path = ROOT / "data" / "corpus" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}

    sources = Counter()
    for row in rows:
        for citation in row["citations"]:
            sources[citation_source(citation)] += 1

    demo = next((r for r in rows if r["id"] == DEMO_ID), None)

    comparison_path = ROOT / "eval" / "model_comparison.json"
    comparison = json.loads(comparison_path.read_text(encoding="utf-8")) if comparison_path.exists() else None

    other = None
    if args.also:
        extra = json.loads(Path(args.also).read_text(encoding="utf-8"))
        other = {
            "split": extra["split"],
            "run_at": extra["run_at"],
            "questions": extra["summary"]["overall"]["questions"],
            "overall": extra["summary"]["overall"],
        }

    data = {
        "model_comparison": comparison,
        "other_split": other,
        "meta": {
            "run_at": payload["run_at"],
            "split": payload["split"],
            "model": payload["model"],
            "embed_model": payload["embed_model"],
            "corpus_fingerprint": payload["corpus_fingerprint"],
            "retrieval_k": payload["retrieval_k"],
            "questions": summary["overall"]["questions"],
        },
        "corpus": {
            "chunks_total": len(chunks),
            "chunks_faa": sum(1 for c in chunks if not c.synthetic),
            "chunks_synthetic": sum(1 for c in chunks if c.synthetic),
            "documents": len({c.doc_id for c in chunks}),
            "pages_indexed": len({c.page_key for c in chunks}),
            "pages_seen": build_stats.get("pages_seen"),
            "pages_dropped": build_stats.get("pages_dropped"),
            "faa_chapters": sorted(manifest.get("chapters", {}), key=lambda k: int(k)),
            "faa_megabytes": round(sum(c["bytes"] for c in manifest.get("chapters", {}).values()) / 1e6, 1)
            if manifest.get("chapters") else None,
        },
        "summary": summary,
        "sources": dict(sources.most_common()),
        "rows": [
            {
                "id": r["id"],
                "kind": r["kind"],
                "question": r["question"],
                "tools_expected": r["tools_expected"],
                "tools_used": r["tools_used"],
                "tool_exact": r["tool_exact"],
                "recall_at_k": r["recall_at_k"],
                "fact_coverage": r["fact_coverage"],
                "citation_coverage": r["citation_coverage"],
                "must_refuse": r["must_refuse"],
                "refused": r["refused"],
                "forbidden_hits": r["forbidden_hits"],
                "seconds": r["seconds"],
            }
            for r in rows
        ],
        "demo": None
        if demo is None
        else {
            "question": demo["question"],
            "answer": demo["answer"],
            "citations": demo["citations"],
            "trace": [
                {"step": s["step"], "tool": s["tool"], "arguments": s["arguments"],
                 "result_summary": s["result_summary"], "seconds": s["seconds"]}
                for s in demo["trace"]
            ],
            "seconds": demo["seconds"],
        },
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("window.DATA = " + json.dumps(data, indent=2) + ";\n", encoding="utf-8")
    overall = summary["overall"]
    print(f"wrote {OUT.relative_to(ROOT)}")
    print(f"  split            {payload['split']} ({overall['questions']} questions)")
    print(f"  tool exact       {overall['tool_exact']}")
    print(f"  recall@k         {overall['recall_at_k']}")
    print(f"  fact coverage    {overall['fact_coverage']}")
    print(f"  citations        {overall['citation_coverage']}")
    print(f"  refusals         {overall['refusal_accuracy']}")
    print(f"  evidence sources {dict(sources)}")
    if other:
        print(f"  also embedded    {other['split']} ({other['questions']} questions)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
