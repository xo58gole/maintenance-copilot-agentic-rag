"""Embed every corpus chunk and commit the vectors.

The vectors are committed deliberately. Without them, a clone with no Ollama
installed would silently fall back to BM25 alone, and the project's hybrid
retrieval numbers would not be reproducible by anyone but the author.

Usage:  python scripts/build_embeddings.py [--batch 16]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from maintenance_copilot.config import settings
from maintenance_copilot.corpus import load_chunks
from maintenance_copilot.llm import OllamaClient, ollama_available

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", type=int, default=16)
    args = parser.parse_args()

    if not ollama_available(settings):
        print(f"ERROR   no Ollama at {settings.ollama_url}. Start Ollama, then re-run.")
        return 1

    chunks = load_chunks(settings.corpus_path)
    client = OllamaClient(settings)
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), args.batch):
        batch = chunks[start : start + args.batch]
        vectors.extend(client.embed([c.text for c in batch]))
        print(f"\rembedded {len(vectors):>5} / {len(chunks)}", end="", flush=True)
    print()

    if len(vectors) != len(chunks):
        print(f"ERROR   got {len(vectors)} vectors for {len(chunks)} chunks")
        return 1

    frame = pd.DataFrame({"chunk_id": [c.chunk_id for c in chunks], "vector": vectors})
    settings.embeddings_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(settings.embeddings_path, index=False)
    print(
        f"wrote {settings.embeddings_path.relative_to(ROOT)}: "
        f"{len(frame)} vectors of {len(vectors[0])} dimensions ({settings.embed_model})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
