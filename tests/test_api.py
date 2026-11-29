from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from maintenance_copilot.api import build_app
from maintenance_copilot.corpus import Chunk
from maintenance_copilot.llm import ChatReply, FakeLLM, ToolCall
from maintenance_copilot.retrieval import Retriever

CORPUS = [
    Chunk("a:10:14:0", "FAA-H-8083-32B", "AMT Powerplant", "10", 14,
          "Borescope inspection of the hot section requires the engine to be cool before the igniter plug is removed.",
          False),
    Chunk("b:2:2:0", "FD001-WI-002", "EGT trend assessment", "§2", 2,
          "SYNTHETIC work instruction. Compare the mean of T50 in sensor_4 over the first twenty cycles with the "
          "mean over the five most recent cycles.", True),
]


def client(mini_db, fixture_settings, llm):
    app = build_app(
        settings=fixture_settings,
        client=llm,
        conn=mini_db,
        retriever=Retriever(CORPUS, None, fixture_settings),
    )
    return TestClient(app)


def test_health_reports_the_corpus_and_the_model(mini_db, fixture_settings):
    body = client(mini_db, fixture_settings, None).get("/health").json()
    assert body["status"] == "ok"
    assert body["corpus_chunks"] > 0          # the committed index, not the test corpus
    assert body["gen_model"] == fixture_settings.gen_model
    assert body["rul_api"] is False           # fixture_settings points at a dead port


def test_the_chat_page_is_served(mini_db, fixture_settings):
    response = client(mini_db, fixture_settings, None).get("/")
    assert response.status_code == 200
    assert "Turbofan maintenance copilot" in response.text


def test_ask_rejects_an_empty_question(mini_db, fixture_settings):
    assert client(mini_db, fixture_settings, None).post("/ask", json={"question": "   "}).status_code == 422


def test_ask_rejects_a_missing_question(mini_db, fixture_settings):
    assert client(mini_db, fixture_settings, None).post("/ask", json={}).status_code == 422


def test_ask_degrades_cleanly_with_no_ollama(mini_db, fixture_settings):
    """Review Focus 1: no model installed must still produce a cited answer, not a 500."""
    response = client(mini_db, fixture_settings, None).post(
        "/ask", json={"question": "what does the manual say about borescope inspection?"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["degraded"] is True
    assert "without a language model" in body["answer"].lower()
    assert body["citations"]
    assert body["trace"][0]["tool"] == "search_manuals"


def test_ask_returns_the_answer_the_citations_and_the_trace(mini_db, fixture_settings):
    llm = FakeLLM(
        [
            ChatReply("", [ToolCall("search_manuals", {"query": "borescope inspection"})]),
            ChatReply("Ready."),
            ChatReply("Let the engine cool before removing the igniter plug [1]."),
        ]
    )
    body = client(mini_db, fixture_settings, llm).post(
        "/ask", json={"question": "how do I borescope the hot section?"}
    ).json()
    assert body["question"] == "how do I borescope the hot section?"
    assert "igniter plug" in body["answer"]
    assert body["citations"][0] == "[1] FAA-H-8083-32B, Ch. 10, p. 14"
    assert body["trace"][0]["tool"] == "search_manuals"
    assert body["citation_coverage"] == 1.0
    assert body["degraded"] is False


def test_an_over_long_question_is_rejected(mini_db, fixture_settings):
    assert client(mini_db, fixture_settings, None).post(
        "/ask", json={"question": "x" * 1001}
    ).status_code == 422
