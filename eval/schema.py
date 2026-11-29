"""The evaluation question set: its shape and its validation.

The schema is deliberately strict. A typo in a gold page label or an expected
tool name would quietly depress a headline number and look like a model failure,
so loading the file validates every field and the test suite checks every gold
page against the built corpus.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

KINDS = {"manual", "sql", "rul_chain", "multi_tool", "ticket", "unanswerable"}
SPLITS = {"dev", "held_out"}
TOOLS = {"search_manuals", "query_sensors", "predict_rul", "draft_ticket"}


@dataclass
class Question:
    id: str
    split: str
    kind: str
    question: str
    expected_tools: list[str] = field(default_factory=list)
    gold_pages: list[str] = field(default_factory=list)
    required_facts: list[str] = field(default_factory=list)
    forbidden_facts: list[str] = field(default_factory=list)
    must_refuse: bool = False
    note: str = ""

    def validate(self) -> None:
        def bad(message: str) -> None:
            raise ValueError(f"question {self.id!r}: {message}")

        if not self.id:
            bad("needs an id")
        if self.split not in SPLITS:
            bad(f"split must be one of {sorted(SPLITS)}, got {self.split!r}")
        if self.kind not in KINDS:
            bad(f"kind must be one of {sorted(KINDS)}, got {self.kind!r}")
        if not self.question.strip():
            bad("needs a question")
        if unknown := set(self.expected_tools) - TOOLS:
            bad(f"unknown expected tool(s): {sorted(unknown)}")
        if self.kind == "unanswerable" and not self.must_refuse:
            bad("an unanswerable question must set must_refuse")
        if self.gold_pages and not all(key.count(":") == 2 for key in self.gold_pages):
            bad("gold_pages entries must look like 'DOC:chapter:page'")
        if self.kind == "rul_chain" and "predict_rul" not in self.expected_tools:
            bad("a rul_chain question must expect predict_rul")


DEFAULT_PATH = Path(__file__).resolve().parent / "questions.yaml"


def load(path: Path | str = DEFAULT_PATH) -> list[Question]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
    questions = [Question(**item) for item in raw]
    for question in questions:
        question.validate()
    if len({q.id for q in questions}) != len(questions):
        raise ValueError("duplicate question ids in the set")
    return questions
