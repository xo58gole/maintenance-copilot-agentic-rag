from __future__ import annotations

import httpx
import pytest

from maintenance_copilot.tools.rul import make_tool
from tests.conftest import SAMPLE_PAYLOAD


def transport(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def live_handler(seen: list[str]):
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path if not request.url.query else f"{request.url.path}?{request.url.query.decode()}")
        if request.url.path.startswith("/sample/"):
            return httpx.Response(200, json=SAMPLE_PAYLOAD["sample"])
        if request.url.path == "/predict":
            return httpx.Response(200, json=SAMPLE_PAYLOAD["predict"])
        if request.url.path == "/explain":
            return httpx.Response(200, json=SAMPLE_PAYLOAD["explain"])
        return httpx.Response(404, json={"detail": "no"})

    return handle


# --- live transport ---------------------------------------------------------

def test_live_transport_calls_sample_then_predict(fixture_settings):
    seen: list[str] = []
    r = make_tool(fixture_settings, transport(live_handler(seen))).run(engine_id=31)
    assert r.ok and r.detail["transport"] == "live"
    assert seen[0].startswith("/sample/31") and seen[1] == "/predict"
    assert r.detail["rul"] == 15.2 and r.detail["risk"] == "high"


def test_citation_names_the_endpoints_and_the_transport(fixture_settings):
    r = make_tool(fixture_settings, transport(live_handler([]))).run(engine_id=31)
    assert any("/predict" in c and "live API" in c for c in r.citations)


def test_factors_become_their_own_evidence(fixture_settings):
    r = make_tool(fixture_settings, transport(live_handler([]))).run(engine_id=31)
    assert any("/explain" in c for c in r.citations)
    assert any("Static pressure" in e.text for e in r.evidence)


def test_a_failing_explain_does_not_lose_the_prediction(fixture_settings):
    def handle(request):
        if request.url.path == "/explain":
            return httpx.Response(500, json={"detail": "boom"})
        return live_handler([])(request)

    r = make_tool(fixture_settings, transport(handle)).run(engine_id=31)
    assert r.ok and r.detail["rul"] == 15.2 and r.detail["factors"] == []


def test_a_404_from_the_api_is_an_answer_not_a_transport_failure(fixture_settings):
    r = make_tool(fixture_settings, transport(lambda _: httpx.Response(404, json={"detail": "nope"}))).run(engine_id=31)
    assert r.ok is False and r.detail["transport"] == "live"
    assert "no engine 31" in r.summary


# --- fixture transport (Review Focus 2) -------------------------------------

def test_falls_back_to_fixture_when_the_api_refuses_the_connection(fixture_settings):
    r = make_tool(fixture_settings).run(engine_id=31)
    assert r.ok and r.detail["transport"] == "fixture"
    assert "recorded" in " ".join(r.citations).lower()
    assert r.detail["rul"] == 15.2


def test_falls_back_to_fixture_on_http_500(fixture_settings):
    r = make_tool(fixture_settings, transport(lambda _: httpx.Response(500, json={}))).run(engine_id=31)
    assert r.detail["transport"] == "fixture" and r.detail["live_error"] == "HTTP 500"


def test_never_invents_a_number_when_there_is_no_fixture(fixture_settings):
    r = make_tool(fixture_settings).run(engine_id=77)
    assert r.ok is False
    assert r.detail.get("rul") is None
    assert "will not estimate" in r.summary


def test_a_non_numeric_engine_is_refused(fixture_settings):
    assert make_tool(fixture_settings).run(engine_id="thirty-one").ok is False


def test_the_tool_schema_is_what_ollama_expects(fixture_settings):
    schema = make_tool(fixture_settings).schema
    assert schema["type"] == "function"
    assert schema["function"]["name"] == "predict_rul"
    assert schema["function"]["parameters"]["required"] == ["engine_id"]
