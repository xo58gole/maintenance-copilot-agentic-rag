from __future__ import annotations

import pytest

from maintenance_copilot.config import settings
from maintenance_copilot.corpus import (
    Chunk,
    chunk_page,
    citation,
    citation_to_page_key,
    is_extractable,
    load_chunks,
    page_key,
)


def make(**kw) -> Chunk:
    base = dict(
        chunk_id="x", doc_id="FAA-H-8083-32B", doc_title="t", chapter="10", page=14,
        text="a" * 80, synthetic=False,
    )
    return Chunk(**(base | kw))


# --- the page-quality gate (Review Focus 5) ---------------------------------

def test_empty_page_is_rejected():
    assert is_extractable("") is False


def test_figure_only_page_is_rejected():
    assert is_extractable("Figure 10-3.  \n \x0c 4 9 2") is False


def test_spaced_digit_noise_is_rejected():
    assert is_extractable("1 0 - 4   2 7 5   3 1 9   8 8 2   4 1 0   7 6 3   9 0 1   2 2 4") is False


def test_a_real_sentence_is_accepted():
    assert is_extractable(
        "Borescope inspection of the hot section requires the engine to be cool to the "
        "touch before the igniter plug is removed."
    ) is True


# --- citations --------------------------------------------------------------

def test_faa_citation_names_chapter_and_page():
    assert citation(make()) == "FAA-H-8083-32B, Ch. 10, p. 14"


def test_synthetic_citation_is_flagged():
    c = make(doc_id="FD001-WI-004", chapter="§2", page=2, synthetic=True)
    assert citation(c) == "[SYNTHETIC] FD001-WI-004 §2"


def test_page_key_is_stable_across_rechunking():
    assert page_key(make(chunk_id="a:0")) == page_key(make(chunk_id="a:7"))


def test_a_citation_round_trips_back_to_its_page_key():
    for chunk in [make(), make(doc_id="FD001-WI-004", chapter="§2", page=2, synthetic=True)]:
        assert citation_to_page_key(citation(chunk)) == page_key(chunk)


def test_an_answers_citation_marker_does_not_break_the_round_trip():
    assert citation_to_page_key("[3] FAA-H-8083-32B, Ch. 10, p. 14") == "FAA-H-8083-32B:10:14"


def test_a_non_document_citation_has_no_page_key():
    assert citation_to_page_key("SQL: select 1") is None
    assert citation_to_page_key("RUL API (live API): GET /sample/31 then POST /predict") is None


# --- chunking ---------------------------------------------------------------

def test_a_chunk_never_spans_two_pages():
    text = ". ".join(f"Sentence number {i} about turbine inspection procedures" for i in range(200))
    chunks = chunk_page(text, doc_id="D", doc_title="T", chapter="1", page=3, synthetic=False)
    assert len(chunks) > 1
    assert {c.page for c in chunks} == {3}


def test_chunk_ids_are_unique_within_a_page():
    text = ". ".join(f"Sentence number {i} about turbine inspection procedures" for i in range(200))
    chunks = chunk_page(text, doc_id="D", doc_title="T", chapter="1", page=3, synthetic=False)
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_a_tiny_page_produces_no_chunk():
    assert chunk_page("Too short.", doc_id="D", doc_title="T", chapter="1", page=1, synthetic=False) == []


# --- the built index --------------------------------------------------------

built = pytest.mark.skipif(not settings.corpus_path.exists(), reason="corpus not built yet")


@pytest.fixture(scope="module")
def chunks():
    return load_chunks(settings.corpus_path)


@built
def test_every_chunk_is_locatable_and_substantial(chunks):
    for c in chunks:
        assert c.doc_id and c.page > 0 and len(c.text.split()) >= 10


@built
def test_synthetic_chunks_are_flagged_in_text_and_citation(chunks):
    synthetic = [c for c in chunks if c.synthetic]
    assert synthetic
    for c in synthetic:
        assert "SYNTHETIC" in c.text
        assert citation(c).startswith("[SYNTHETIC]")


@built
def test_faa_chunks_are_never_flagged_synthetic(chunks):
    faa = [c for c in chunks if c.doc_id.startswith("FAA")]
    assert faa, "the FAA handbook is missing from the index"
    assert all(not c.synthetic for c in faa)


@built
def test_every_chunk_in_the_index_round_trips_through_its_citation(chunks):
    """The retrieval metric reads page identity back out of printed citations."""
    broken = [c.chunk_id for c in chunks if citation_to_page_key(citation(c)) != page_key(c)]
    assert broken == []


@built
def test_synthetic_corpus_does_not_restate_project_03_thresholds(chunks):
    """Risk bands come from the RUL API alone, never from a document."""
    text = " ".join(c.text for c in chunks if c.synthetic)
    assert "30 cycles" not in text and "75 cycles" not in text
