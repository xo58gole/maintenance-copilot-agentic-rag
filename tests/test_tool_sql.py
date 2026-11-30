from __future__ import annotations

import pytest

from maintenance_copilot.config import load_settings
from maintenance_copilot.llm import ChatReply, FakeLLM
from maintenance_copilot.tools.sql import (
    UnsafeSQL,
    declined,
    extract_sql,
    fallback_sql,
    label_columns,
    make_tool,
    unsupported_sensors,
    validate,
)

SETTINGS = load_settings({})


# --- the safety gate (Review Focus 4) ---------------------------------------

@pytest.mark.parametrize(
    "bad",
    [
        "drop table readings",
        "delete from readings",
        "insert into tickets values (1)",
        "update engines set true_rul = 0",
        "select 1; drop table readings",
        "select * from readings into outfile 'x'",
        "attach 'evil.db' as e",
        "copy readings to 'out.csv'",
        "pragma database_list",
        "create table t as select 1",
        "",
    ],
)
def test_unsafe_sql_is_refused_before_execution(bad):
    with pytest.raises(UnsafeSQL):
        validate(bad)


def test_a_semicolon_inside_a_string_literal_is_not_a_second_statement():
    assert validate("select 'a;b' as x") .startswith("select 'a;b'")


def test_safe_select_passes_and_gets_a_row_cap():
    assert validate("select engine_id from engines where true_rul < 20", row_cap=50).endswith("limit 50")


def test_an_existing_limit_is_left_alone():
    assert validate("select engine_id from engines limit 3").count("limit") == 1


def test_with_clause_is_allowed():
    assert validate("with x as (select 1 as a) select a from x")


# --- pulling SQL out of a model reply ---------------------------------------

def test_fenced_sql_is_extracted():
    assert extract_sql("Here you go:\n```sql\nselect 1\n```") == "select 1"


def test_chatty_reply_is_trimmed_to_the_statement():
    assert extract_sql("Sure! select engine_id from engines").startswith("select engine_id")


# --- the tool ---------------------------------------------------------------

def tool(mini_db, reply: str):
    return make_tool(mini_db, FakeLLM([ChatReply(reply)]), SETTINGS)


def test_tool_reports_the_sql_it_ran(mini_db):
    r = tool(mini_db, "select total_cycles from engines where engine_id = 31").run(
        question="how many cycles has engine 31 run"
    )
    assert r.ok
    assert "select total_cycles" in r.detail["sql"]
    assert r.citations and r.citations[0].startswith("SQL: ")
    assert r.detail["rows"] == [{"total_cycles": 200}]


def test_unknown_engine_returns_zero_rows_and_says_so(mini_db):
    """Review Focus 3: a missing engine must not become a description of another engine."""
    r = tool(mini_db, "select total_cycles from engines where engine_id = 999").run(
        question="what is the latest cycle for engine 999"
    )
    assert r.ok and r.detail["rows"] == []
    assert "no record" in r.summary.lower()


def test_a_refused_query_reports_the_rejection_not_a_result(mini_db):
    r = tool(mini_db, "drop table engines").run(question="delete everything")
    assert r.ok is False
    assert r.detail["rejected_sql"] == "drop table engines"
    assert mini_db.execute("select count(*) from engines").fetchone()[0] == 2


def test_a_broken_query_is_reported_as_a_failure(mini_db):
    r = tool(mini_db, "select nonexistent_column from engines").run(question="anything")
    assert r.ok is False and "failed to run" in r.summary


def test_row_cap_is_enforced(mini_db):
    settings = load_settings({"MC_SQL_ROW_CAP": "2"})
    t = make_tool(mini_db, FakeLLM([ChatReply("select * from readings")]), settings)
    assert len(t.run(question="list every reading").detail["rows"]) <= 2


def test_empty_question_is_refused_without_calling_the_model(mini_db):
    t = make_tool(mini_db, FakeLLM([]), SETTINGS)
    assert t.run(question="   ").ok is False


# --- the no-model path ------------------------------------------------------

def test_fallback_handles_an_engine_question():
    assert "engine_id = 31" in fallback_sql("why is engine 31 at risk?")


def test_fallback_declines_a_question_with_no_engine():
    assert fallback_sql("which engines are worst?") is None


def test_tool_without_a_model_answers_an_engine_question(mini_db):
    r = make_tool(mini_db, None, SETTINGS).run(question="tell me about engine 31")
    assert r.ok and r.detail["rows"][0]["total_cycles"] == 200


def test_tool_without_a_model_says_what_it_cannot_do(mini_db):
    r = make_tool(mini_db, None, SETTINGS).run(question="which engines are worst?")
    assert r.ok is False and "without a language model" in r.summary.lower()


# --- a quantity the fleet does not record -----------------------------------

@pytest.mark.parametrize(
    "reply, expected",
    [
        ("NOT RECORDED: oil level", "oil level"),
        ("NOT RECORDED: vibration.", "vibration"),
        ("not recorded: fuel burn\nnothing else", "fuel burn"),
        ("select sensor_4 from readings", None),
        ("", None),
    ],
)
def test_the_sql_writer_can_decline_instead_of_substituting_a_column(reply, expected):
    assert declined(reply) == expected


def test_a_declined_question_runs_no_query_and_substitutes_nothing(mini_db):
    fake = FakeLLM([ChatReply("NOT RECORDED: vibration")])
    r = make_tool(mini_db, fake, SETTINGS).run(question="what was the vibration reading on engine 31 at cycle 50?")
    assert r.ok and r.detail["not_recorded"] == "vibration"
    assert "sql" not in r.detail and "does not record vibration" in r.summary
    assert "no column in the schema records" in r.citations[0]


def test_a_row_preview_names_what_each_sensor_column_measures(mini_db):
    fake = FakeLLM([ChatReply("select sensor_4 from readings where engine_id = 31 and cycle = 1")])
    r = make_tool(mini_db, fake, SETTINGS).run(question="what is the exhaust gas temperature on engine 31?")
    assert r.ok and "sensor_4 is T50" in r.evidence[0].text


def test_labelling_leaves_a_preview_with_no_sensor_columns_alone():
    assert label_columns("total_cycles=200", ["total_cycles"]) == "total_cycles=200"


@pytest.mark.parametrize(
    "question, sql, trips",
    [
        ("what was the vibration reading on engine 31?", "select sensor_4 from readings", True),
        ("what is the oil level on engine 31?", "select sensor_11 from readings", True),
        ("what is the exhaust gas temperature on engine 31?", "select sensor_4 from readings", False),
        ("what is sensor_4 on engine 31?", "select sensor_4 from readings", False),
        ("what is T50 on engine 31?", "select sensor_4 from readings", False),
        ("what is the static pressure at HPC outlet?", "select sensor_11 from readings", False),
        ("how many cycles has engine 31 run?", "select total_cycles from engines", False),
    ],
)
def test_a_sensor_column_the_question_never_asked_about_is_refused(question, sql, trips):
    assert bool(unsupported_sensors(question, sql)) is trips


def test_a_substituted_sensor_column_is_refused_before_the_query_runs(mini_db):
    fake = FakeLLM([ChatReply("select sensor_4 from readings where engine_id = 31 and cycle = 1")])
    r = make_tool(mini_db, fake, SETTINGS).run(question="what was the vibration reading on engine 31?")
    assert r.ok and "was not run" in r.summary and r.detail["unsupported_columns"]
    assert "rows" not in r.detail
