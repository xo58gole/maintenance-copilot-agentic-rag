from __future__ import annotations

import json

import pytest

from maintenance_copilot.agent import (
    Answer,
    ask,
    deterministic_route,
    engine_id_in,
    offered_tools,
    template_answer,
    validate_call,
)
from maintenance_copilot.config import load_settings
from maintenance_copilot.llm import ChatReply, FakeLLM, ToolCall
from maintenance_copilot.tools import Evidence, Tool, ToolResult, obj

SETTINGS = load_settings({})
QUESTION = "Why is engine 31 at high risk and what should I do?"


def stub(name: str, parameters: dict, result: ToolResult, calls: list | None = None) -> Tool:
    def run(**kwargs):
        if calls is not None:
            calls.append((name, kwargs))
        return result

    return Tool(name=name, description=name, parameters=parameters, run=run)


def tools(calls: list | None = None) -> list[Tool]:
    return [
        stub(
            "predict_rul",
            obj({"engine_id": {"type": "integer"}}, ["engine_id"]),
            ToolResult(True, "risk high", [Evidence("RUL API (live API): GET /sample/31 then POST /predict",
                                                    "predicted_rul = 15.2 cycles, risk_level = high")]),
            calls,
        ),
        stub(
            "search_manuals",
            obj({"query": {"type": "string"}, "k": {"type": "integer"}}, ["query"]),
            ToolResult(True, "1 passage", [Evidence("FAA-H-8083-32B, Ch. 10, p. 14", "Borescope the hot section.")]),
            calls,
        ),
        stub(
            "query_sensors",
            obj({"question": {"type": "string"}}, ["question"]),
            ToolResult(True, "1 row", [Evidence("SQL: select 1", "total_cycles=200")]),
            calls,
        ),
        stub(
            "draft_ticket",
            obj({"engine_id": {"type": "integer"}, "problem": {"type": "string"},
                 "actions": {"type": "array", "items": {"type": "string"}}}, ["engine_id", "problem", "actions"]),
            ToolResult(True, "drafted", [Evidence("Drafted ticket MC-031", "high priority")]),
            calls,
        ),
    ]


def call(name: str, **arguments) -> ChatReply:
    return ChatReply("", [ToolCall(name, arguments)])


# --- argument validation ----------------------------------------------------

def test_unknown_tool_is_rejected_with_the_available_names():
    _, error = validate_call({t.name: t for t in tools()}, "nope", {})
    assert "no tool called" in error and "predict_rul" in error


def test_missing_required_argument_is_rejected():
    _, error = validate_call({t.name: t for t in tools()}, "predict_rul", {})
    assert "missing the required argument" in error


def test_a_string_engine_id_is_coerced_to_an_integer():
    coerced, error = validate_call({t.name: t for t in tools()}, "predict_rul", {"engine_id": "31"})
    assert error is None and coerced == {"engine_id": 31}


def test_a_string_passed_where_an_array_belongs_is_wrapped():
    coerced, _ = validate_call(
        {t.name: t for t in tools()}, "draft_ticket",
        {"engine_id": 31, "problem": "x", "actions": "borescope"},
    )
    assert coerced["actions"] == ["borescope"]


def test_an_unparseable_engine_id_is_an_error_not_a_crash():
    _, error = validate_call({t.name: t for t in tools()}, "predict_rul", {"engine_id": "thirty-one"})
    assert "must be an integer" in error


def test_unexpected_arguments_are_dropped():
    coerced, _ = validate_call({t.name: t for t in tools()}, "predict_rul", {"engine_id": 31, "colour": "red"})
    assert coerced == {"engine_id": 31}


# --- keyword routing --------------------------------------------------------

@pytest.mark.parametrize(
    "question,expected",
    [
        ("why is engine 31 at high risk?", "predict_rul"),
        ("how many cycles has engine 31 run?", "query_sensors"),
        ("what does the manual say about borescope inspection?", "search_manuals"),
        ("what is the remaining life?", "search_manuals"),  # risk words but no engine number
        ("", None),
    ],
)
def test_deterministic_route(question, expected):
    assert deterministic_route(question) == expected


def test_engine_number_is_found_in_a_sentence():
    assert engine_id_in("why is engine 31 at risk") == 31
    assert engine_id_in("no numbers here") is None


def test_the_fallback_never_drafts_a_ticket():
    """An action with a side effect must be the model's decision, not a keyword match."""
    assert deterministic_route("raise a ticket for engine 31") != "draft_ticket"


# --- the graph --------------------------------------------------------------

def test_a_two_step_chain_runs_in_order():
    calls: list = []
    fake = FakeLLM(
        [
            call("predict_rul", engine_id=31),
            call("search_manuals", query="borescope inspection hot section"),
            ChatReply("Ready."),
            ChatReply("Engine 31 is at high risk with 15.2 cycles left [1]. Borescope the hot section [2]."),
        ]
    )
    answer = ask(QUESTION, tools(calls), fake, SETTINGS)
    assert answer.tools_used == ["predict_rul", "search_manuals"]
    assert [c[0] for c in calls] == ["predict_rul", "search_manuals"]
    assert answer.stop_reason == "answered"


def test_citations_are_numbered_across_every_tool_that_ran():
    fake = FakeLLM(
        [
            call("predict_rul", engine_id=31),
            call("search_manuals", query="borescope"),
            ChatReply("Ready."),
            ChatReply("Risk is high [1]. Borescope the hot section [2]."),
        ]
    )
    answer = ask(QUESTION, tools(), fake, SETTINGS)
    assert answer.citations[0].startswith("[1] RUL API")
    assert answer.citations[1].startswith("[2] FAA-H-8083-32B")


def test_a_malformed_tool_call_is_retried_once_with_the_schema_error():
    fake = FakeLLM(
        [
            call("no_such_tool"),
            call("search_manuals", query="borescope"),
            ChatReply("Ready."),
            ChatReply("Borescope the hot section [1]."),
        ]
    )
    answer = ask("what does the manual say about borescope inspection?", tools(), fake, SETTINGS)
    assert answer.tools_used == ["search_manuals"]
    assert answer.trace[0].retried is True
    assert any("could not be used" in m["content"] for m in fake.calls[1][0] if m["role"] == "user")


def test_two_malformed_calls_fall_back_to_the_keyword_route():
    fake = FakeLLM(
        [
            call("no_such_tool"),
            call("still_not_a_tool"),
            ChatReply("Ready."),
            ChatReply("Borescope the hot section [1]."),
        ]
    )
    answer = ask("what does the manual say about borescope inspection?", tools(), fake, SETTINGS)
    assert answer.trace[-1].fell_back is True
    assert answer.trace[-1].tool == "search_manuals"


def test_calling_the_same_tool_with_the_same_arguments_twice_is_refused():
    """Measured on llama3.2:3b this was the biggest waste in the loop: five identical calls."""
    fake = FakeLLM(
        [
            call("search_manuals", query="borescope"),
            call("search_manuals", query="borescope"),
            call("search_manuals", query="borescope"),
            ChatReply("Borescope the hot section [1]."),
        ]
    )
    answer = ask(QUESTION, tools(), fake, SETTINGS)
    assert len(answer.trace) == 1
    assert answer.stop_reason == "repeated_tool_call"
    assert any(
        "already called" in m["content"] for sent, _ in fake.calls for m in sent if m["role"] == "user"
    )


def test_the_same_tool_with_different_arguments_is_allowed():
    calls: list = []
    fake = FakeLLM(
        [
            call("search_manuals", query="borescope"),
            call("search_manuals", query="oil filter"),
            ChatReply("Ready."),
            ChatReply("Borescope the hot section [1]."),
        ]
    )
    answer = ask(QUESTION, tools(calls), fake, SETTINGS)
    assert len(answer.trace) == 2
    assert [c[1]["query"] for c in calls] == ["borescope", "oil filter"]


def test_the_step_cap_stops_the_loop_and_records_why():
    # Distinct arguments, so the duplicate guard does not fire first.
    fake = FakeLLM(
        [
            call("search_manuals", query="a"),
            call("search_manuals", query="b"),
            ChatReply("Borescope the hot section [1]."),
        ]
    )
    answer = ask(QUESTION, tools(), fake, load_settings({"MC_MAX_STEPS": "2"}))
    assert len(answer.trace) == 2
    assert answer.stop_reason == "step_cap"


def test_the_time_cap_stops_the_loop_before_any_tool_runs():
    fake = FakeLLM([call("search_manuals", query="x")], repeat_last=True)
    answer = ask(QUESTION, tools(), fake, load_settings({"MC_MAX_SECONDS": "0"}))
    assert answer.trace == []
    assert answer.stop_reason == "time_cap"


def test_the_trace_records_arguments_and_a_result_for_every_step():
    fake = FakeLLM([call("predict_rul", engine_id=31), ChatReply("Ready."), ChatReply("Risk is high [1].")])
    answer = ask(QUESTION, tools(), fake, SETTINGS)
    step = answer.trace[0]
    assert step.arguments == {"engine_id": 31} and step.result_summary == "risk high" and step.ok


def test_a_tool_that_raises_does_not_take_the_answer_down():
    def boom(**kwargs):
        raise RuntimeError("database on fire")

    broken = [Tool("predict_rul", "d", obj({"engine_id": {"type": "integer"}}, ["engine_id"]), boom)]
    fake = FakeLLM([call("predict_rul", engine_id=31), ChatReply("Ready."), ChatReply("No data was available.")])
    answer = ask(QUESTION, broken, fake, SETTINGS)
    assert answer.trace[0].ok is False
    assert "RuntimeError" in answer.trace[0].result_summary


def test_an_uncited_answer_is_replaced_by_a_refusal():
    fake = FakeLLM(
        [
            call("predict_rul", engine_id=31),
            ChatReply("Ready."),
            ChatReply("Engine 31 will fail on Tuesday."),
            ChatReply("It will fail on Tuesday, I am sure of it."),
        ]
    )
    answer = ask(QUESTION, tools(), fake, SETTINGS)
    assert "could not ground" in answer.text.lower()
    assert answer.citation_coverage == 0.0


def test_a_draft_with_no_markers_is_asked_for_again_before_being_refused():
    fake = FakeLLM(
        [
            call("predict_rul", engine_id=31),
            ChatReply("Ready."),
            ChatReply("The predicted remaining life is 15.2 cycles."),
            ChatReply("The predicted remaining life is 15.2 cycles [1]."),
        ]
    )
    answer = ask(QUESTION, tools(), fake, SETTINGS)
    assert answer.text == "The predicted remaining life is 15.2 cycles [1]."
    assert answer.citation_coverage == 1.0
    assert not fake.script, "the retry should have consumed the second draft"
    assert [s.tool for s in answer.trace] == ["predict_rul", None]
    assert "no citation marker" in answer.trace[-1].result_summary


@pytest.mark.parametrize(
    "question, offered",
    [
        ("Why is engine 31 at high risk and what should I do?", False),
        ("What should I do about engine 34?", False),
        # Both of these mention a ticket without asking for one.
        ("At what exhaust gas temperature rise does the work instruction require a medium priority ticket?", False),
        ("Can a high priority ticket be deferred?", False),
        ("Raise a high priority ticket for engine 31 to inspect the hot section.", True),
        ("Engine 34 needs a compressor section inspection. Draft the ticket at high priority.", True),
        ("Draft a medium priority ticket for engine 42 about a rising exhaust gas temperature trend.", True),
        ("Open a work order for engine 12.", True),
    ],
)
def test_draft_ticket_is_only_offered_when_a_ticket_was_asked_for(question, offered):
    names = [t.name for t in offered_tools(question, tools())]
    assert ("draft_ticket" in names) is offered
    assert len(names) == 4 if offered else len(names) == 3


def test_the_model_never_sees_the_ticket_tool_on_a_diagnosis_question():
    fake = FakeLLM([call("predict_rul", engine_id=31), ChatReply("Ready."), ChatReply("Risk is high [1].")])
    ask(QUESTION, tools(), fake, SETTINGS)
    schemas = json.dumps(fake.calls[0][1])
    assert "predict_rul" in schemas and "draft_ticket" not in schemas


def test_a_cited_first_draft_is_not_asked_for_twice():
    fake = FakeLLM([call("predict_rul", engine_id=31), ChatReply("Ready."), ChatReply("Risk is high [1].")])
    answer = ask(QUESTION, tools(), fake, SETTINGS)
    assert answer.text == "Risk is high [1]."
    assert [s.tool for s in answer.trace] == ["predict_rul"]


def test_answer_serialises_for_the_api():
    fake = FakeLLM([call("predict_rul", engine_id=31), ChatReply("Ready."), ChatReply("Risk is high [1].")])
    payload = ask(QUESTION, tools(), fake, SETTINGS).to_dict()
    assert set(payload) >= {"answer", "citations", "trace", "degraded", "stop_reason", "citation_coverage"}
    assert payload["trace"][0]["tool"] == "predict_rul"


# --- the no-model path (Review Focus 1) -------------------------------------

def test_without_a_model_one_tool_runs_and_the_answer_is_quoted():
    answer = ask("what does the manual say about borescope inspection?", tools(), None, SETTINGS)
    assert answer.degraded is True
    assert answer.tools_used == ["search_manuals"]
    assert "without a language model" in answer.text.lower()
    assert answer.citations and "[1]" in answer.text


def test_without_a_model_an_unroutable_question_says_so():
    answer = ask("", tools(), None, SETTINGS)
    assert answer.degraded and answer.stop_reason == "no_usable_tool"


def test_template_answer_cites_every_sentence():
    text = template_answer([{"marker": "[1]", "citation": "c", "text": "The pressure fell."}])
    assert text == "The pressure fell [1]."


# --- refusal is reported by the system, not read off the wording -------------

def test_the_composer_can_say_the_evidence_does_not_answer_the_question():
    fake = FakeLLM(
        [
            call("query_sensors", question="vibration on engine 31"),
            ChatReply("Ready."),
            ChatReply("NO ANSWER IN EVIDENCE: no vibration channel is recorded"),
        ]
    )
    answer = ask("What was the vibration reading on engine 31?", tools(), fake, SETTINGS)
    assert answer.refused is True
    assert "could not answer that" in answer.text and "no vibration channel" in answer.text
    assert answer.citation_coverage == 1.0, "a refusal asserts nothing, so nothing is uncited"
    assert not fake.script, "a refusal must not be sent back for citation markers"


def test_an_answer_whose_every_source_found_nothing_is_a_refusal():
    empty = [
        stub(
            "query_sensors",
            obj({"question": {"type": "string"}}, ["question"]),
            ToolResult(True, "no rows", [Evidence("SQL: select 1", "0 rows returned.")], declined=True),
        )
    ]
    fake = FakeLLM([call("query_sensors", question="x"), ChatReply("Ready."), ChatReply("Nothing was found [1].")])
    assert ask("How many cycles has engine 250 run?", empty, fake, SETTINGS).refused is True


def test_a_grounded_answer_is_not_a_refusal():
    fake = FakeLLM([call("predict_rul", engine_id=31), ChatReply("Ready."), ChatReply("Risk is high [1].")])
    answer = ask(QUESTION, tools(), fake, SETTINGS)
    assert answer.refused is False and answer.to_dict()["refused"] is False


def test_an_ungrounded_answer_counts_as_a_refusal():
    fake = FakeLLM(
        [
            call("predict_rul", engine_id=31),
            ChatReply("Ready."),
            ChatReply("Engine 31 will fail on Tuesday."),
            ChatReply("It will fail on Tuesday."),
        ]
    )
    answer = ask(QUESTION, tools(), fake, SETTINGS)
    assert answer.refused is True and "could not ground" in answer.text.lower()
