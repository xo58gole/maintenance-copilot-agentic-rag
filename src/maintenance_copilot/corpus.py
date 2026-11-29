"""The manual corpus: chunks, their citations, and the page-quality gate.

A chunk never spans a page boundary. That is deliberate: every citation this
system prints names a page a reader can open and check, so a chunk that straddled
two pages would make its own citation a lie.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

CHUNK_CHARS = 1200
CHUNK_OVERLAP_SENTENCES = 1


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    doc_title: str
    chapter: str
    page: int
    text: str
    synthetic: bool

    @property
    def citation(self) -> str:
        return citation(self)

    @property
    def page_key(self) -> str:
        return page_key(self)


def citation(chunk: Chunk) -> str:
    """The string a technician sees. Synthetic sources are always flagged."""
    if chunk.synthetic:
        return f"[SYNTHETIC] {chunk.doc_id} {chunk.chapter}"
    return f"{chunk.doc_id}, Ch. {chunk.chapter}, p. {chunk.page}"


def page_key(chunk: Chunk) -> str:
    """Stable identity of the page a chunk came from, used to score retrieval."""
    return f"{chunk.doc_id}:{chunk.chapter}:{chunk.page}"


def citation_to_page_key(text: str) -> str | None:
    """Invert :func:`citation`, so retrieval can be scored from a printed answer.

    The evaluation only ever sees the citation strings an answer carries, so this
    is the bridge back to page identity. ``test_corpus`` round-trips every chunk
    in the index through citation and back to guarantee the two stay in step.
    """
    text = (text or "").strip()
    text = re.sub(r"^\[\d+\]\s*", "", text)  # drop the answer's own marker
    if found := re.match(r"\[SYNTHETIC\]\s+(\S+)\s+§(\d+)", text):
        return f"{found.group(1)}:§{found.group(2)}:{found.group(2)}"
    if found := re.match(r"(\S+),\s*Ch\.\s*(\S+?),\s*p\.\s*(\d+)", text):
        return f"{found.group(1)}:{found.group(2)}:{found.group(3)}"
    return None


def is_extractable(page_text: str) -> bool:
    """False for pages that came out of the PDF as noise rather than prose.

    FAA handbook pages are image-heavy; a page that is mostly a diagram extracts
    as stray figure numbers and spaced digits. Indexing that is worse than
    dropping it, because it pollutes retrieval with unanswerable citations.
    """
    text = page_text.strip()
    if len(text) < 60:
        return False
    if len(re.findall(r"[A-Za-z]{2,}", text)) < 12:
        return False
    return sum(c.isalpha() for c in text) / len(text) >= 0.55


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip())
    return [p for p in parts if p]


def chunk_page(
    text: str, *, doc_id: str, doc_title: str, chapter: str, page: int, synthetic: bool
) -> list[Chunk]:
    """Split one page into chunks of roughly CHUNK_CHARS, never crossing the page."""
    chunks: list[Chunk] = []
    current: list[str] = []
    sentences = split_sentences(text)

    def flush() -> None:
        if not current:
            return
        body = " ".join(current).strip()
        if len(body) < 60:
            return
        chunks.append(
            Chunk(
                chunk_id=f"{doc_id}:{chapter}:{page}:{len(chunks)}",
                doc_id=doc_id,
                doc_title=doc_title,
                chapter=chapter,
                page=page,
                text=body,
                synthetic=synthetic,
            )
        )

    for sentence in sentences:
        current.append(sentence)
        if sum(len(s) + 1 for s in current) >= CHUNK_CHARS:
            flush()
            current = current[-CHUNK_OVERLAP_SENTENCES:] if CHUNK_OVERLAP_SENTENCES else []
    flush()
    return chunks


def save_chunks(chunks: list[Chunk], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for chunk in chunks:
            fh.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")


def load_chunks(path: Path) -> list[Chunk]:
    if not Path(path).exists():
        raise FileNotFoundError(f"{path} missing. Run: python scripts/build_corpus.py")
    with Path(path).open(encoding="utf-8") as fh:
        return [Chunk(**json.loads(line)) for line in fh if line.strip()]
