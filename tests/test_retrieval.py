from __future__ import annotations

import numpy as np
import pytest

from maintenance_copilot.config import load_settings
from maintenance_copilot.corpus import Chunk
from maintenance_copilot.llm import FakeLLM
from maintenance_copilot.retrieval import Retriever, rrf_fuse, tokenize

SETTINGS = load_settings({})


def chunk(i: int, text: str, synthetic: bool = True) -> Chunk:
    return Chunk(
        chunk_id=f"D:1:{i}:0", doc_id="FD001-WI-001", doc_title="t", chapter=f"§{i}", page=i,
        text=text, synthetic=synthetic,
    )


CORPUS = [
    chunk(1, "Borescope inspection of the hot section requires the engine to be cool before the igniter plug is removed."),
    chunk(2, "Static pressure at the high pressure compressor outlet is recorded in sensor_11 and designated Ps30."),
    chunk(3, "Exhaust gas temperature analogue T50 is recorded in sensor_4 and rises with hot section deterioration."),
    chunk(4, "Ticket priority is low, medium or high and a high priority ticket cannot be deferred."),
    chunk(5, "Oil filter replacement and debris check records whether metallic particles were present."),
]


# --- fusion -----------------------------------------------------------------

def test_rrf_prefers_a_chunk_ranked_well_by_both_retrievers():
    scores = rrf_fuse([["b", "a"], ["x", "a"]], rrf_k=60)
    assert scores["a"] > scores["b"]


def test_rrf_beats_a_single_list_winner_when_the_other_list_disagrees():
    bm25 = ["b"] + [f"f{i}" for i in range(18)] + ["a"]   # a at rank 20, b at rank 1
    dense = ["z", "a"]                                     # a at rank 2
    scores = rrf_fuse([bm25, dense], rrf_k=60)
    assert scores["a"] > scores["b"]


def test_tokenizer_keeps_sensor_identifiers_whole():
    assert "sensor_11" in tokenize("Check sensor_11 against baseline.")


# --- retriever --------------------------------------------------------------

def test_search_without_embeddings_falls_back_to_bm25_and_says_so():
    hits = Retriever(CORPUS, None, SETTINGS).search("borescope inspection", k=3)
    assert hits
    assert all(h.dense_rank is None for h in hits)
    assert hits[0].chunk.page == 1


def test_search_without_a_client_does_not_use_the_vectors():
    embeddings = np.array(FakeLLM().embed([c.text for c in CORPUS]), dtype=np.float32)
    hits = Retriever(CORPUS, embeddings, SETTINGS).search("borescope inspection", k=3)
    assert all(h.dense_rank is None for h in hits)


def test_hybrid_search_reports_both_ranks():
    fake = FakeLLM()
    embeddings = np.array(fake.embed([c.text for c in CORPUS]), dtype=np.float32)
    hits = Retriever(CORPUS, embeddings, SETTINGS).search("borescope inspection", k=5, client=fake)
    assert any(h.bm25_rank is not None and h.dense_rank is not None for h in hits)


def test_dense_only_query_still_returns_something():
    """A paraphrase sharing no tokens with any chunk gets nothing from BM25."""
    fake = FakeLLM()
    embeddings = np.array(fake.embed([c.text for c in CORPUS]), dtype=np.float32)
    retriever = Retriever(CORPUS, embeddings, SETTINGS)
    assert retriever._bm25_ranking("zzz qqq") == []
    assert retriever.search("zzz qqq", client=fake)


def test_hits_carry_page_level_citations():
    for hit in Retriever(CORPUS, None, SETTINGS).search("ticket priority", k=2):
        assert hit.chunk.page > 0 and hit.citation.startswith("[SYNTHETIC]")


def test_k_is_respected():
    assert len(Retriever(CORPUS, None, SETTINGS).search("inspection", k=2)) <= 2


def test_an_empty_corpus_is_refused():
    with pytest.raises(ValueError):
        Retriever([], None, SETTINGS)


def test_dimension_mismatch_is_a_clear_error():
    embeddings = np.array(FakeLLM(dim=8).embed([c.text for c in CORPUS]), dtype=np.float32)
    retriever = Retriever(CORPUS, embeddings, SETTINGS)
    with pytest.raises(ValueError, match="embedding model changed"):
        retriever.search("inspection", client=FakeLLM(dim=32))
