"""Hybrid retrieval: BM25 and dense embeddings, fused by reciprocal rank.

Neither half is enough on its own. BM25 finds the exact token a technician typed
("borescope", "sensor_11") and is useless when they paraphrase. Dense retrieval
finds the paraphrase and drifts on rare identifiers. Reciprocal rank fusion needs
no score calibration between the two, which matters because BM25 scores and
cosine similarities are not on the same scale.

Dense retrieval needs an embedding model. When one is not available the retriever
degrades to BM25 alone and says so in every hit (``dense_rank is None``), rather
than pretending the hybrid ran.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from .config import Settings, settings as default_settings
from .corpus import Chunk, load_chunks
from .llm import LLMClient

POOL = 50  # how deep each retriever's ranking goes into the fusion


@dataclass
class Hit:
    chunk: Chunk
    score: float
    bm25_rank: int | None
    dense_rank: int | None

    @property
    def citation(self) -> str:
        return self.chunk.citation


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def rrf_fuse(rankings: list[list[str]], rrf_k: int = 60) -> dict[str, float]:
    """Reciprocal rank fusion over several ranked lists of ids (best first)."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for position, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + position)
    return scores


def _unit(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=-1, keepdims=True)
    return matrix / np.where(norms == 0, 1.0, norms)


def load_embeddings(path: Path, chunks: list[Chunk]) -> np.ndarray:
    """Load the committed vectors and check they still line up with the chunks."""
    import pandas as pd

    frame = pd.read_parquet(path)
    by_id = dict(zip(frame["chunk_id"], frame["vector"]))
    missing = [c.chunk_id for c in chunks if c.chunk_id not in by_id]
    if missing:
        raise ValueError(
            f"{len(missing)} chunks have no embedding (first: {missing[0]}). "
            "The corpus was rebuilt without rebuilding the vectors: run scripts/build_embeddings.py"
        )
    return _unit(np.array([list(by_id[c.chunk_id]) for c in chunks], dtype=np.float32))


class Retriever:
    def __init__(self, chunks: list[Chunk], embeddings: np.ndarray | None, settings: Settings | None = None) -> None:
        if not chunks:
            raise ValueError("the corpus is empty")
        self.chunks = chunks
        self.embeddings = embeddings
        self.settings = settings or default_settings
        tokens = [tokenize(c.text) for c in chunks]
        self._bm25 = BM25Okapi(tokens)
        self._token_sets = [set(t) for t in tokens]
        self._by_id = {c.chunk_id: c for c in chunks}

    @classmethod
    def from_files(cls, settings: Settings | None = None, *, require_dense: bool = False) -> Retriever:
        s = settings or default_settings
        chunks = load_chunks(s.corpus_path)
        embeddings = None
        if Path(s.embeddings_path).exists():
            embeddings = load_embeddings(s.embeddings_path, chunks)
        elif require_dense:
            raise FileNotFoundError(f"{s.embeddings_path} missing. Run: python scripts/build_embeddings.py")
        return cls(chunks, embeddings, s)

    @property
    def dense_available(self) -> bool:
        return self.embeddings is not None

    def _bm25_ranking(self, query: str) -> list[str]:
        """Chunks sharing at least one token with the query, best BM25 score first.

        The overlap test, rather than a score threshold, decides what counts as a
        candidate: Okapi BM25 gives a negative IDF to any term present in more than
        half the documents, so on a small corpus a perfectly good match can score
        below zero and a threshold would discard every hit.
        """
        terms = set(tokenize(query))
        if not terms:
            return []
        scores = self._bm25.get_scores(list(terms))
        candidates = [i for i, tokens in enumerate(self._token_sets) if tokens & terms]
        candidates.sort(key=lambda i: (-scores[i], self.chunks[i].chunk_id))
        return [self.chunks[i].chunk_id for i in candidates[:POOL]]

    def _dense_ranking(self, query: str, client: LLMClient) -> list[str]:
        vector = _unit(np.array(client.embed([query])[0], dtype=np.float32))
        if vector.shape[-1] != self.embeddings.shape[1]:
            raise ValueError(
                f"query embedding has {vector.shape[-1]} dimensions but the index has "
                f"{self.embeddings.shape[1]}: the embedding model changed since the vectors were built"
            )
        sims = self.embeddings @ vector
        return [self.chunks[i].chunk_id for i in np.argsort(-sims)[:POOL]]

    def search(self, query: str, k: int | None = None, client: LLMClient | None = None) -> list[Hit]:
        k = k or self.settings.retrieval_k
        bm25 = self._bm25_ranking(query)
        dense: list[str] = []
        if self.embeddings is not None and client is not None:
            dense = self._dense_ranking(query, client)

        rankings = [r for r in (bm25, dense) if r]
        if not rankings:
            return []
        scores = rrf_fuse(rankings, self.settings.rrf_k)
        bm25_at = {key: i for i, key in enumerate(bm25, start=1)}
        dense_at = {key: i for i, key in enumerate(dense, start=1)}
        best = sorted(scores, key=lambda key: (-scores[key], key))[:k]
        return [
            Hit(chunk=self._by_id[key], score=scores[key], bm25_rank=bm25_at.get(key), dense_rank=dense_at.get(key))
            for key in best
        ]
