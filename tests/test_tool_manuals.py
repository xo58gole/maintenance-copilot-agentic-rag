from __future__ import annotations

from maintenance_copilot.config import load_settings
from maintenance_copilot.corpus import Chunk
from maintenance_copilot.retrieval import Retriever
from maintenance_copilot.tools.manuals import make_tool

SETTINGS = load_settings({})

CORPUS = [
    Chunk("a:1:1:0", "FAA-H-8083-32B", "AMT Powerplant", "10", 14,
          "Borescope inspection of the hot section requires the engine to be cool before the igniter plug is removed.",
          False),
    Chunk("b:1:2:0", "FD001-WI-002", "EGT trend assessment", "§2", 2,
          "SYNTHETIC work instruction. Compare the mean of T50 in sensor_4 over the first twenty cycles with the "
          "mean over the five most recent cycles.", True),
]


def tool():
    return make_tool(Retriever(CORPUS, None, SETTINGS))


def test_citations_name_the_document_chapter_and_page():
    r = tool().run(query="borescope inspection")
    assert r.ok and r.citations[0] == "FAA-H-8083-32B, Ch. 10, p. 14"
    assert r.detail["pages"][0] == "FAA-H-8083-32B:10:14"


def test_a_synthetic_hit_is_flagged():
    r = tool().run(query="T50 sensor_4 mean of the first twenty cycles")
    assert any(c.startswith("[SYNTHETIC]") for c in r.citations)


def test_no_match_says_the_manuals_do_not_cover_it():
    r = tool().run(query="zzzqqq hydraulic accumulator precharge")
    assert r.ok and r.evidence == [] and "do not appear to cover" in r.summary


def test_an_empty_query_is_refused():
    assert tool().run(query="  ").ok is False


def test_the_result_reports_whether_dense_retrieval_ran():
    assert tool().run(query="borescope").detail["dense"] is False


def test_evidence_text_is_capped():
    long_chunk = Chunk("c:1:1:0", "D", "T", "1", 1, "word " * 500, False)
    r = make_tool(Retriever([long_chunk], None, SETTINGS)).run(query="word")
    assert len(r.evidence[0].text) <= 700
