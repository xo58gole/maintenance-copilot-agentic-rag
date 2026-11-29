from __future__ import annotations

import pytest

from maintenance_copilot.citations import coverage, enforce, is_factual


def test_factual_sentence_without_a_citation_is_dropped_with_a_visible_note():
    e = enforce(
        "Engine 31 has 8 cycles of life left [1]. It will fail on Tuesday.",
        allowed=["[1] SQL: select true_rul from engines where engine_id = 31"],
    )
    assert "Tuesday" not in e.text
    assert "removed" in e.text.lower()
    assert e.dropped == ["It will fail on Tuesday."]


def test_a_marker_that_names_no_source_is_reported_and_not_trusted():
    e = enforce("Engine 31 is serviceable [9].", allowed=["[1] x"])
    assert e.unknown_markers == ["[9]"]
    assert "serviceable" not in e.text


def test_offers_and_questions_do_not_need_citations():
    e = enforce(
        "The exhaust gas temperature has risen against baseline [1]. Let me know if you want a ticket raised.",
        allowed=["[1] FAA-H-8083-32B, Ch. 10, p. 14"],
    )
    assert e.coverage == 1.0
    assert "Let me know" in e.text


def test_coverage_is_the_share_of_factual_sentences_carrying_a_marker():
    assert coverage("A [1]. B. C [2].") == pytest.approx(2 / 3)


def test_coverage_of_an_answer_with_no_claims_is_one():
    assert coverage("Would you like me to look that up?") == 1.0


def test_a_fully_uncited_answer_becomes_an_explicit_refusal():
    e = enforce("Engine 31 is failing and must be removed.", allowed=[])
    assert "could not ground" in e.text.lower()
    assert e.coverage == 0.0


def test_an_empty_answer_is_a_refusal_not_an_empty_string():
    assert "could not ground" in enforce("", allowed=["[1] x"]).text.lower()


@pytest.mark.parametrize(
    "sentence,factual",
    [
        ("Schedule a borescope inspection of the hot section.", True),
        ("The risk level is high.", True),
        ("Engine 31 has run 200 cycles.", True),
        ("Shall I draft a ticket?", False),
        ("Let me know if you need the full history.", False),
        ("I can draft a ticket for this.", False),
    ],
)
def test_what_counts_as_a_claim(sentence, factual):
    assert is_factual(sentence) is factual


def test_a_cited_sentence_keeps_its_marker_for_the_reader():
    e = enforce("Risk level is high [2].", allowed=["[1] a", "[2] b"])
    assert "[2]" in e.text
