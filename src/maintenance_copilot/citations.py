"""Make "every claim carries a citation" true rather than merely requested.

A 4-billion-parameter model told to cite every sentence will cite most of them.
The gap between most and every is exactly where a maintenance assistant becomes
dangerous, so the composed answer is checked here and any factual sentence with
no usable citation marker is removed, visibly.

A sentence is factual unless it is a question or a first-person offer. Anything
containing a number is always factual, because numbers are the claims that get
acted on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MARKER = re.compile(r"\[(\d+)\]")

HEDGE = re.compile(
    r"^(let me know|if you (want|would like)|i can\b|i could not|i will not|i checked|i have checked"
    r"|i looked|would you like|shall i|do you want|here is what|tell me\b|say the word)",
    re.IGNORECASE,
)

DROP_NOTE = "(One or more sentences were removed because no cited source supported them.)"
UNGROUNDED = (
    "I could not ground an answer in the available sources, so I am not going to give one. "
    "Nothing below is supported by a manual passage, a database query or the model service."
)


@dataclass
class Enforced:
    text: str
    coverage: float
    dropped: list[str] = field(default_factory=list)
    unknown_markers: list[str] = field(default_factory=list)


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def is_factual(sentence: str) -> bool:
    s = sentence.strip()
    if not s:
        return False
    if s.endswith("?"):
        return False
    if re.search(r"\d", s):
        return True
    return not HEDGE.match(s)


def coverage(text: str) -> float:
    """Share of factual sentences that carry a citation marker."""
    factual = [s for s in split_sentences(text) if is_factual(s)]
    if not factual:
        return 1.0
    return sum(bool(MARKER.search(s)) for s in factual) / len(factual)


def _allowed_numbers(allowed: list[str]) -> set[str]:
    numbers = set()
    for item in allowed or []:
        if found := MARKER.search(item):
            numbers.add(found.group(1))
    return numbers


def enforce(text: str, allowed: list[str]) -> Enforced:
    """Strip unsupported factual sentences and report what was removed."""
    permitted = _allowed_numbers(allowed)
    kept: list[str] = []
    dropped: list[str] = []
    unknown: list[str] = []
    factual_count = 0
    cited_count = 0

    for sentence in split_sentences(text):
        markers = MARKER.findall(sentence)
        bad = [m for m in markers if m not in permitted]
        unknown.extend(f"[{m}]" for m in bad)
        good = [m for m in markers if m in permitted]

        if not is_factual(sentence):
            kept.append(sentence)
            continue

        factual_count += 1
        if good:
            cited_count += 1
            kept.append(sentence)
        else:
            dropped.append(sentence)

    if not kept or factual_count and not cited_count:
        body = UNGROUNDED
        if dropped:
            body = f"{UNGROUNDED}\n\n{DROP_NOTE}"
        return Enforced(text=body, coverage=0.0, dropped=dropped, unknown_markers=unknown)

    body = " ".join(kept)
    if dropped:
        body = f"{body}\n\n{DROP_NOTE}"
    return Enforced(
        text=body,
        coverage=1.0 if factual_count == 0 else cited_count / factual_count,
        dropped=dropped,
        unknown_markers=unknown,
    )
