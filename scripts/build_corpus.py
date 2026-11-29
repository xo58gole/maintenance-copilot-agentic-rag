"""Extract and chunk the manual corpus into data/corpus/chunks.jsonl.

Two sources: the downloaded public-domain FAA chapters, and the synthetic FD001
work instructions in data/manuals_synthetic/. Pages that extract as noise are
dropped and counted; the count is reported honestly in the README.

Usage:  python scripts/build_corpus.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader

from maintenance_copilot.corpus import Chunk, chunk_page, is_extractable, save_chunks

ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = ROOT / "data" / "manuals_pdf"
SYNTHETIC_DIR = ROOT / "data" / "manuals_synthetic"
MANIFEST = ROOT / "data" / "corpus" / "manifest.json"
OUT = ROOT / "data" / "corpus" / "chunks.jsonl"
STATS = ROOT / "data" / "corpus" / "build_stats.json"


def faa_chunks() -> tuple[list[Chunk], dict]:
    if not MANIFEST.exists():
        print("note    no FAA manifest; run scripts/fetch_manuals.py to include the handbook")
        return [], {"pages_seen": 0, "pages_dropped": 0}
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    chunks, seen, dropped = [], 0, 0
    for chapter, info in sorted(manifest["chapters"].items(), key=lambda kv: int(kv[0])):
        path = PDF_DIR / info["file"]
        if not path.exists():
            print(f"note    chapter {chapter} PDF missing, skipped")
            continue
        reader = PdfReader(str(path))
        for index, page in enumerate(reader.pages, start=1):
            seen += 1
            text = page.extract_text() or ""
            if not is_extractable(text):
                dropped += 1
                continue
            chunks.extend(
                chunk_page(
                    text,
                    doc_id=manifest["doc_id"],
                    doc_title=manifest["doc_title"],
                    chapter=chapter,
                    page=index,
                    synthetic=False,
                )
            )
        print(f"ok      chapter {chapter}: {len(reader.pages)} pages")
    return chunks, {"pages_seen": seen, "pages_dropped": dropped}


def synthetic_chunks() -> list[Chunk]:
    chunks = []
    for path in sorted(SYNTHETIC_DIR.glob("FD001-WI-*.md")):
        text = path.read_text(encoding="utf-8")
        if "SYNTHETIC" not in text:
            raise RuntimeError(f"{path.name} has no SYNTHETIC banner")
        doc_id = path.stem
        title_match = re.search(r"^#\s+(.*)$", text, re.MULTILINE)
        doc_title = title_match.group(1).strip() if title_match else doc_id
        # Sections are "## §N ..." headings; each becomes its own citable unit.
        sections = re.split(r"^##\s+", text, flags=re.MULTILINE)[1:]
        for number, section in enumerate(sections, start=1):
            heading, _, body = section.partition("\n")
            marker = re.match(r"\s*(§\d+)", heading)
            label = marker.group(1) if marker else f"§{number}"
            banner = "SYNTHETIC work instruction, not a real maintenance document."
            chunks.extend(
                chunk_page(
                    f"{banner} {doc_title}. {heading.strip()}. {body.strip()}",
                    doc_id=doc_id,
                    doc_title=doc_title,
                    chapter=label,
                    page=number,
                    synthetic=True,
                )
            )
    return chunks


def main() -> int:
    faa, stats = faa_chunks()
    synthetic = synthetic_chunks()
    if not synthetic:
        print("ERROR   no synthetic work instructions found in data/manuals_synthetic/")
        return 1
    chunks = faa + synthetic
    save_chunks(chunks, OUT)
    stats |= {
        "chunks_total": len(chunks),
        "chunks_faa": len(faa),
        "chunks_synthetic": len(synthetic),
        "documents": len({c.doc_id for c in chunks}),
    }
    STATS.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(
        f"wrote {OUT.relative_to(ROOT)}: {len(chunks)} chunks "
        f"({len(faa)} FAA, {len(synthetic)} synthetic); "
        f"{stats['pages_dropped']} of {stats['pages_seen']} PDF pages dropped as unextractable"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
