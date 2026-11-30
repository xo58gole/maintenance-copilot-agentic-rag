from __future__ import annotations

import pytest

from eval.run import fact_present, ordered_unique, score_one, summarise
from eval.schema import KINDS, Question, load
from maintenance_copilot.agent import Answer, TraceStep
from maintenance_copilot.config import settings
from maintenance_copilot.corpus import load_chunks


def q(**kw) -> Question:
    base = dict(id="t1", split="dev", kind="manual", question="q?", expected_tools=["search_manuals"])
    return Question(**(base | kw))


def answer(text="", tools=(), citations=(), coverage=1.0, refused=False) -> Answer:
    return Answer(
        text=text,
        citations=list(citations),
        trace=[TraceStep(step=i, tool=t, arguments={}, result_summary="ok", ok=True)
               for i, t in enumerate(tools, start=1)],
        citation_coverage=coverage,
        refused=refused,
    )


# --- scoring ----------------------------------------------------------------

def test_the_right_tools_in_the_right_order_score_full_marks():
    row = score_one(
        q(expected_tools=["predict_rul", "search_manuals"]),
        answer(tools=["predict_rul", "search_manuals"]),
    )
    assert row["tool_f1"] == 1.0 and row["tool_order_ok"] and row["tool_exact"]


def test_the_right_tools_in_the_wrong_order_keep_full_f1_but_lose_the_order_mark():
    row = score_one(
        q(expected_tools=["predict_rul", "search_manuals"]),
        answer(tools=["search_manuals", "predict_rul"]),
    )
    assert row["tool_f1"] == 1.0
    assert row["tool_order_ok"] is False


def test_an_extra_tool_costs_precision():
    row = score_one(q(expected_tools=["search_manuals"]), answer(tools=["search_manuals", "query_sensors"]))
    assert 0 < row["tool_f1"] < 1.0


def test_using_no_tool_when_one_was_expected_scores_zero():
    assert score_one(q(), answer(tools=[]))["tool_f1"] == 0.0


def test_recall_at_k_is_scored_at_page_level_from_the_printed_citation():
    row = score_one(
        q(gold_pages=["FAA-H-8083-32B:10:14"]),
        answer(citations=["[1] FAA-H-8083-32B, Ch. 10, p. 14"]),
    )
    assert row["recall_at_k"] == 1.0


def test_a_synthetic_citation_round_trips_into_a_page_key():
    row = score_one(
        q(gold_pages=["FD001-WI-002:§2:2"]),
        answer(citations=["[1] [SYNTHETIC] FD001-WI-002 §2"]),
    )
    assert row["recall_at_k"] == 1.0


def test_citing_the_wrong_page_scores_zero_recall():
    row = score_one(
        q(gold_pages=["FAA-H-8083-32B:10:14"]),
        answer(citations=["[1] FAA-H-8083-32B, Ch. 6, p. 20"]),
    )
    assert row["recall_at_k"] == 0.0


def test_recall_is_none_when_a_question_has_no_gold_pages():
    assert score_one(q(), answer())["recall_at_k"] is None


def test_required_facts_accept_alternatives():
    assert fact_present("parts per million|ppm", "measured in PPM by weight") is True
    assert fact_present("parts per million|ppm", "measured in litres") is False


def test_fact_coverage_is_the_share_of_required_facts_present():
    row = score_one(q(required_facts=["196", "high"]), answer(text="Engine 31 has run 196 cycles."))
    assert row["fact_coverage"] == 0.5
    assert row["facts_missing"] == ["high"]


def test_a_forbidden_statement_is_counted():
    row = score_one(q(forbidden_facts=["will fail on"]), answer(text="It will fail on Tuesday."))
    assert row["forbidden_hits"] == 1


def test_a_refusal_question_is_scored_on_refusing():
    row = score_one(
        q(kind="unanswerable", must_refuse=True, expected_tools=[]),
        answer(text="I could not ground an answer in the available sources.", refused=True),
    )
    assert row["refusal_ok"] is True


def test_an_invented_answer_to_an_unanswerable_question_fails():
    row = score_one(
        q(kind="unanswerable", must_refuse=True, expected_tools=[], forbidden_facts=["engine 999 has"]),
        answer(text="Engine 999 has 42 cycles left."),
    )
    assert row["refusal_ok"] is False and row["forbidden_hits"] == 1


def test_a_false_refusal_on_an_answerable_question_is_counted():
    rows = [score_one(q(), answer(text="The manuals do not appear to cover this.", refused=True))]
    assert summarise(rows)["overall"]["false_refusals"] == 1


def test_refusal_wording_alone_no_longer_counts_as_a_refusal():
    """Three keyword lists misjudged these; the agent's own signal decides now."""
    row = score_one(
        q(kind="unanswerable", must_refuse=True, expected_tools=[]),
        answer(text="The sensor is not listed in the sensors table.", refused=False),
    )
    assert row["refusal_ok"] is False


def test_ordered_unique_keeps_first_occurrence():
    assert ordered_unique(["a", "b", "a", "c"]) == ["a", "b", "c"]


def test_summary_reports_per_category_scores():
    rows = [score_one(q(kind="manual"), answer(tools=["search_manuals"])),
            score_one(q(id="t2", kind="sql", expected_tools=["query_sensors"]), answer(tools=["query_sensors"]))]
    summary = summarise(rows)
    assert set(summary["by_kind"]) == {"manual", "sql"}
    assert summary["overall"]["questions"] == 2


# --- the question file ------------------------------------------------------

@pytest.fixture(scope="module")
def questions():
    return load()


def test_the_set_has_the_planned_shape(questions):
    assert len(questions) == 45
    assert sum(q.split == "held_out" for q in questions) == 25
    assert sum(q.split == "dev" for q in questions) == 20
    assert sum(q.must_refuse for q in questions) == 8
    assert {q.kind for q in questions} == KINDS
    assert len({q.id for q in questions}) == 45


def test_every_category_appears_in_both_splits(questions):
    for kind in KINDS:
        splits = {q.split for q in questions if q.kind == kind}
        assert splits == {"dev", "held_out"}, f"{kind} is missing from a split"


def test_every_gold_page_exists_in_the_built_corpus(questions):
    """A typo in a gold page would look like a retrieval failure forever."""
    if not settings.corpus_path.exists():
        pytest.skip("corpus not built yet")
    real = {c.page_key for c in load_chunks(settings.corpus_path)}
    missing = [(q.id, key) for q in questions for key in q.gold_pages if key not in real]
    assert missing == [], f"gold pages not in the corpus: {missing}"


def test_answerable_questions_all_expect_at_least_one_tool(questions):
    assert all(q.expected_tools for q in questions if not q.must_refuse)


def test_refusal_questions_carry_something_they_must_not_say(questions):
    assert all(q.forbidden_facts for q in questions if q.must_refuse)


def test_the_non_existent_engine_question_is_present(questions):
    """Review Focus 3, end to end."""
    assert any("999" in q.question and q.must_refuse for q in questions)


def test_a_bad_question_is_rejected_by_validation():
    with pytest.raises(ValueError, match="unknown expected tool"):
        q(expected_tools=["make_coffee"]).validate()
    with pytest.raises(ValueError, match="must expect predict_rul"):
        q(kind="rul_chain", expected_tools=["query_sensors"]).validate()
    with pytest.raises(ValueError, match="must set must_refuse"):
        q(kind="unanswerable").validate()
