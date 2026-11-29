"""An optional local-model judge. Treat its number as indicative, not as a result.

A 4-billion-parameter model grading its own family's answers is a weak judge, and
reporting its score as a headline would be dishonest. It exists here for one
narrow purpose: to catch answers that satisfy the deterministic rubric's keyword
checks while still reading as nonsense. It is opt-in (``--judge``), reported in
its own column, and labelled weak everywhere it appears.
"""

from __future__ import annotations

import re
import statistics as stats

from maintenance_copilot.llm import LLMClient

PROMPT = """You are grading one answer from a maintenance assistant. Be strict.

Question: {question}

Required facts the answer should contain:
{facts}

The answer:
{answer}

Score the answer 2 if it states the required facts and nothing false, 1 if it is
partly right or incomplete, 0 if it is wrong, empty or invents something.
Reply with the digit only."""


def judge_one(row: dict, required_facts: list[str], client: LLMClient) -> int | None:
    reply = client.chat(
        [
            {"role": "system", "content": "You grade answers. You reply with a single digit: 0, 1 or 2."},
            {
                "role": "user",
                "content": PROMPT.format(
                    question=row["question"],
                    facts="\n".join(f"- {f}" for f in required_facts) or "- (none specified)",
                    answer=row["answer"] or "(empty)",
                ),
            },
        ]
    )
    found = re.search(r"[012]", reply.text or "")
    return int(found.group(0)) if found else None


def judge_all(rows: list[dict], questions: list, client: LLMClient) -> dict:
    by_id = {q.id: q for q in questions}
    scores: dict[str, int] = {}
    for index, row in enumerate(rows, start=1):
        question = by_id.get(row["id"])
        print(f"  judging [{index:>2}/{len(rows)}] {row['id']}", flush=True)
        score = judge_one(row, question.required_facts if question else [], client)
        if score is not None:
            scores[row["id"]] = score
    return {
        "model": "same local model as the answers, so this is a weak judge",
        "scored": len(scores),
        "mean": round(stats.fmean(scores.values()), 3) if scores else 0.0,
        "scores": scores,
    }
