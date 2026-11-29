from __future__ import annotations

import pytest

from maintenance_copilot.config import load_settings
from maintenance_copilot.llm import ChatReply, FakeLLM, ToolCall, ollama_available


def test_fake_llm_returns_scripted_replies_in_order():
    fake = FakeLLM(
        [
            ChatReply("", [ToolCall("search_manuals", {"query": "borescope"})], {}),
            ChatReply("done", [], {}),
        ]
    )
    assert fake.chat([]).tool_calls[0].name == "search_manuals"
    assert fake.chat([]).text == "done"


def test_fake_llm_raises_when_script_exhausted():
    with pytest.raises(AssertionError):
        FakeLLM([]).chat([])


def test_fake_llm_embeddings_are_deterministic_and_normalised():
    fake = FakeLLM()
    first, second = fake.embed(["engine 31 borescope"]), fake.embed(["engine 31 borescope"])
    assert first == second
    assert sum(v * v for v in first[0]) == pytest.approx(1.0)


def test_ollama_available_false_when_nothing_listening(unused_port):
    assert ollama_available(load_settings({"MC_OLLAMA_URL": f"http://127.0.0.1:{unused_port}"})) is False
