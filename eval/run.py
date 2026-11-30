"""Run the evaluation and write eval/results.json and eval/results.md.

    python -m eval.run                      the held-out split, the headline numbers
    python -m eval.run --split dev          the tuning split
    python -m eval.run --kind sql           one category
    python -m eval.run --ids q07,q12        named questions
    python -m eval.run --judge              add the weak local-model judge column
    python -m eval.run --no-cache           ignore cached answers

Answers are cached per question, keyed by the question text, the model name and a
hash of the corpus, so a run that crashes can be resumed and retrieval tuning
does not mean paying for every answer again. Every number the README and the web
page show comes out of results.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics as stats
import sys
import time
from dataclasses import asdict
from pathlib import Path

from maintenance_copilot.agent import Answer, ask
from maintenance_copilot.api import build_tools, _open_db
from maintenance_copilot.config import load_settings
from maintenance_copilot.corpus import citation_to_page_key
from maintenance_copilot.llm import OllamaClient, ollama_available
from maintenance_copilot.retrieval import Retriever

from eval.schema import KINDS, Question, load

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "eval" / ".cache"
RESULTS_JSON = ROOT / "eval" / "results.json"
RESULTS_MD = ROOT / "eval" / "results.md"

# A refusal is an answer that declines rather than invents. The first group is the
# phrases this system produces itself, from the citation enforcer and the tools. The
# second group was added after the first held-out run: the list had assumed a refusal
# always arrives in one of the canned phrasings, but the model also declines in its own
# prose, and "The sensor_22 is not listed in the sensors table, so we cannot determine
# what it measures" was scored as an invented answer. Each of these was checked against
# all 25 answers of that run: they flip that one question and no answerable one, so they
# do not manufacture false refusals.
REFUSAL_MARKERS = (
    "could not ground",
    "do not appear to cover",
    "does not appear to cover",
    "no record matching",
    "returned no rows",
    "will not estimate",
    "no remaining-life prediction is available",
    "no engine",
    "not available",
    "cannot answer",
    "do not have",
    "does not cover",
    "not listed",
    "cannot determine",
    "unable to determine",
    "does not provide any information",
    "no such",
    "does not exist",
)


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower())


def fact_present(fact: str, answer: str) -> bool:
    """A required fact may offer alternatives separated by '|'; any one counts."""
    haystack = normalise(answer)
    return any(normalise(part) in haystack for part in fact.split("|") if part.strip())


def ordered_unique(items: list[str]) -> list[str]:
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def score_one(question: Question, answer: Answer) -> dict:
    used = ordered_unique(answer.tools_used)
    expected = ordered_unique(question.expected_tools)

    overlap = len(set(used) & set(expected))
    precision = overlap / len(used) if used else (1.0 if not expected else 0.0)
    recall = overlap / len(expected) if expected else (1.0 if not used else 0.0)
    tool_f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)

    cited_pages = {key for key in (citation_to_page_key(c) for c in answer.citations) if key}
    if question.gold_pages:
        recall_at_k = len(set(question.gold_pages) & cited_pages) / len(set(question.gold_pages))
    else:
        recall_at_k = None

    facts = [fact_present(f, answer.text) for f in question.required_facts]
    forbidden = [f for f in question.forbidden_facts if fact_present(f, answer.text)]
    refused = any(marker in normalise(answer.text) for marker in REFUSAL_MARKERS)

    return {
        "id": question.id,
        "split": question.split,
        "kind": question.kind,
        "question": question.question,
        "tools_expected": expected,
        "tools_used": used,
        "tool_f1": round(tool_f1, 4),
        "tool_exact": used == expected,
        "tool_order_ok": set(used) == set(expected) and used == expected,
        "recall_at_k": None if recall_at_k is None else round(recall_at_k, 4),
        "cited_pages": sorted(cited_pages),
        "fact_coverage": None if not facts else round(sum(facts) / len(facts), 4),
        "facts_missing": [f for f, hit in zip(question.required_facts, facts) if not hit],
        "forbidden_hits": len(forbidden),
        "forbidden_found": forbidden,
        "citation_coverage": round(answer.citation_coverage, 4),
        "must_refuse": question.must_refuse,
        "refused": refused,
        "refusal_ok": refused if question.must_refuse else None,
        "stop_reason": answer.stop_reason,
        "retries": sum(1 for s in answer.trace if s.retried),
        "fallbacks": sum(1 for s in answer.trace if s.fell_back),
        "degraded": answer.degraded,
        "seconds": round(answer.seconds, 2),
        "answer": answer.text,
        "citations": answer.citations,
        "trace": [asdict(s) for s in answer.trace],
    }


def corpus_fingerprint(settings) -> str:
    data = Path(settings.corpus_path).read_bytes()
    return hashlib.sha256(data).hexdigest()[:12]


def cache_key(question: Question, settings, fingerprint: str) -> Path:
    raw = f"{question.id}|{question.question}|{settings.gen_model}|{fingerprint}"
    return CACHE / f"{question.id}-{hashlib.sha256(raw.encode()).hexdigest()[:10]}.json"


def _mean(values: list) -> float | None:
    clean = [v for v in values if v is not None]
    return round(stats.fmean(clean), 4) if clean else None


def summarise(rows: list[dict]) -> dict:
    def over(subset: list[dict]) -> dict:
        return {
            "questions": len(subset),
            "tool_f1": _mean([r["tool_f1"] for r in subset]),
            "tool_exact": _mean([1.0 if r["tool_exact"] else 0.0 for r in subset]),
            "tool_order_ok": _mean([1.0 if r["tool_order_ok"] else 0.0 for r in subset]),
            "recall_at_k": _mean([r["recall_at_k"] for r in subset]),
            "fact_coverage": _mean([r["fact_coverage"] for r in subset]),
            "citation_coverage": _mean([r["citation_coverage"] for r in subset]),
            "forbidden_hits": sum(r["forbidden_hits"] for r in subset),
            "refusal_accuracy": _mean([1.0 if r["refusal_ok"] else 0.0 for r in subset if r["must_refuse"]]),
            "false_refusals": sum(1 for r in subset if not r["must_refuse"] and r["refused"]),
            "retries": sum(r["retries"] for r in subset),
            "fallbacks": sum(r["fallbacks"] for r in subset),
            "median_seconds": None if not subset else round(stats.median([r["seconds"] for r in subset]), 2),
        }

    return {
        "overall": over(rows),
        "by_kind": {kind: over([r for r in rows if r["kind"] == kind]) for kind in sorted(KINDS)
                    if any(r["kind"] == kind for r in rows)},
    }


def markdown(payload: dict) -> str:
    overall = payload["summary"]["overall"]
    pct = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"
    lines = [
        f"# Evaluation results ({payload['split']} split)",
        "",
        f"Model `{payload['model']}`, {overall['questions']} questions, "
        f"corpus `{payload['corpus_fingerprint']}`, run {payload['run_at']}.",
        "",
        "| Metric | Score |",
        "| --- | --- |",
        f"| Tool choice (exact sequence) | {pct(overall['tool_exact'])} |",
        f"| Tool choice (F1 over the set) | {pct(overall['tool_f1'])} |",
        f"| Retrieval recall@k (page level) | {pct(overall['recall_at_k'])} |",
        f"| Answer fact coverage | {pct(overall['fact_coverage'])} |",
        f"| Citation coverage | {pct(overall['citation_coverage'])} |",
        f"| Refusal accuracy (unanswerable questions) | {pct(overall['refusal_accuracy'])} |",
        f"| Forbidden statements made | {overall['forbidden_hits']} |",
        f"| False refusals on answerable questions | {overall['false_refusals']} |",
        f"| Schema retries / keyword fallbacks | {overall['retries']} / {overall['fallbacks']} |",
        f"| Median answer time | {overall['median_seconds']} s |",
        "",
        "## By category",
        "",
        "| Category | n | Tool exact | Recall@k | Facts | Citations |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for kind, scores in payload["summary"]["by_kind"].items():
        lines.append(
            f"| {kind} | {scores['questions']} | {pct(scores['tool_exact'])} | "
            f"{pct(scores['recall_at_k'])} | {pct(scores['fact_coverage'])} | {pct(scores['citation_coverage'])} |"
        )
    if payload.get("judge"):
        lines += ["", f"Weak local judge (`{payload['model']}`) mean score: "
                      f"{payload['judge']['mean']:.2f} of 2. Treat as indicative only."]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="held_out", choices=["dev", "held_out", "all"])
    parser.add_argument("--kind", default=None, choices=sorted(KINDS))
    parser.add_argument("--ids", default=None, help="comma-separated question ids")
    parser.add_argument("--judge", action="store_true", help="add the weak local-model judge")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    settings = load_settings()
    questions = load()
    if args.split != "all":
        questions = [q for q in questions if q.split == args.split]
    if args.kind:
        questions = [q for q in questions if q.kind == args.kind]
    if args.ids:
        wanted = {i.strip() for i in args.ids.split(",")}
        questions = [q for q in questions if q.id in wanted]
    if args.limit:
        questions = questions[: args.limit]
    if not questions:
        print("no questions matched those filters")
        return 1

    if not ollama_available(settings):
        print(f"ERROR   no Ollama at {settings.ollama_url}. The evaluation needs the model.")
        return 1

    client = OllamaClient(settings)
    write_conn, read_conn = _open_db(settings)
    retriever = Retriever.from_files(settings)
    tools = build_tools(settings, client, read_conn, write_conn, retriever)
    fingerprint = corpus_fingerprint(settings)
    CACHE.mkdir(parents=True, exist_ok=True)

    rows, cached_count = [], 0
    for index, question in enumerate(questions, start=1):
        path = cache_key(question, settings, fingerprint)
        if path.exists() and not args.no_cache:
            rows.append(json.loads(path.read_text(encoding="utf-8")))
            cached_count += 1
            print(f"[{index:>2}/{len(questions)}] {question.id} cached")
            continue
        print(f"[{index:>2}/{len(questions)}] {question.id} {question.kind:<13} ", end="", flush=True)
        answer = ask(question.question, tools, client, settings)
        row = score_one(question, answer)
        path.write_text(json.dumps(row, indent=2), encoding="utf-8")
        rows.append(row)
        print(f"tools={','.join(row['tools_used']) or '-':<34} {row['seconds']:>6.1f}s")

    payload = {
        "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "split": args.split,
        "model": settings.gen_model,
        "embed_model": settings.embed_model,
        "corpus_fingerprint": fingerprint,
        "retrieval_k": settings.retrieval_k,
        "cached": cached_count,
        "summary": summarise(rows),
        "results": rows,
    }

    if args.judge:
        from eval.judge import judge_all

        payload["judge"] = judge_all(rows, questions, client)

    RESULTS_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    RESULTS_MD.write_text(markdown(payload), encoding="utf-8")
    print("\n" + markdown(payload))
    print(f"wrote {RESULTS_JSON.relative_to(ROOT)} and {RESULTS_MD.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
