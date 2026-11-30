"""Tool 3: remaining useful life, from the turbofan-rul-predictor API.

This tool never computes or guesses a remaining-life figure. It either gets one
from the model service or reports that it could not. Two transports:

* ``live``    the running API. GET /sample/{id} returns exactly the body that
              POST /predict expects, so the chain is two calls; /explain with
              use_llm=false adds the per-sensor factors at no LLM cost.
* ``fixture`` a response recorded earlier and committed to this repo, so the
              evaluation is reproducible by someone who has not built project 03.

Whichever was used is stated in the result and in the citation. Risk bands belong
to the model service; this module only quotes what it is told.
"""

from __future__ import annotations

import json

import httpx

from ..config import Settings
from . import Evidence, Tool, ToolResult, obj

DESCRIPTION = (
    "Get the predicted remaining useful life and risk level for one engine from the "
    "remaining-life model service, with the sensor factors that drive the prediction. Use this "
    "whenever the question is about risk, remaining life, how long an engine has left, or why an "
    "engine is flagged. This is the only valid source of a risk classification."
)


def _fixture_path(settings: Settings, engine_id: int):
    return settings.fixtures_dir / f"engine_{engine_id}.json"


def _live(engine_id: int, settings: Settings, http: httpx.Client) -> dict:
    base = settings.rul_api_url.rstrip("/")
    sample = http.get(f"{base}/sample/{engine_id}", params={"last_n": 30}).raise_for_status().json()
    prediction = http.post(f"{base}/predict", json=sample).raise_for_status().json()
    endpoints = [f"/sample/{engine_id}", "/predict"]
    payload = {"sample": sample, "predict": prediction, "endpoints": endpoints}
    # Factors are a bonus: a failure here must not lose the prediction we already have.
    try:
        payload["explain"] = (
            http.post(f"{base}/explain", json=sample, params={"use_llm": "false"}).raise_for_status().json()
        )
        endpoints.append("/explain?use_llm=false")
    except Exception:
        payload["explain"] = None
    return payload


def _format(engine_id: int, payload: dict, transport: str) -> ToolResult:
    prediction = payload["predict"]
    endpoints = payload.get("endpoints") or [f"/sample/{engine_id}", "/predict"]
    where = "live API" if transport == "live" else "recorded API response"
    citation = f"RUL API ({where}): GET {endpoints[0]} then POST /predict"

    rul = prediction["predicted_rul"]
    risk = prediction["risk_level"]
    evidence = [
        Evidence(
            citation=citation,
            # Spelled out rather than passed through as the API's `cycles_used` field:
            # given the raw name, the model reported "the engine has already used 30
            # cycles", which is the length of the input window, not the engine's age
            # (engine 31 has run 196 cycles). The evidence has to be unambiguous,
            # because citation checking catches an uncited sentence, not a wrong one.
            text=(
                f"predicted_rul = {rul} cycles remaining, risk_level = {risk}, "
                f"model = {prediction.get('model')}, computed from the most recent "
                f"{prediction.get('cycles_used')} cycles of sensor history "
                f"(the width of the model's input window, not the engine's age)"
            ),
        )
    ]

    factors = (payload.get("explain") or {}).get("factors") or []
    if factors:
        top = factors[: min(5, len(factors))]
        evidence.append(
            Evidence(
                citation=f"RUL API ({where}): POST /explain?use_llm=false",
                text="; ".join(
                    f"{f['feature']} ({f['description']}) costs {f['impact_cycles']} cycles, "
                    f"now {f['current_value']} against a healthy {f['healthy_value']}"
                    for f in top
                ),
            )
        )

    return ToolResult(
        ok=True,
        summary=(
            f"Engine {engine_id}: predicted remaining useful life {rul} cycles, "
            f"risk level {risk}, from the {where}."
        ),
        evidence=evidence,
        detail={
            "engine_id": engine_id,
            "rul": rul,
            "risk": risk,
            "transport": transport,
            "endpoints": endpoints,
            "model": prediction.get("model"),
            "cycles_used": prediction.get("cycles_used"),
            "factors": factors,
        },
    )


def make_tool(settings: Settings, http: httpx.Client | None = None) -> Tool:
    client = http or httpx.Client(timeout=30.0)

    def run(engine_id: int) -> ToolResult:
        try:
            engine_id = int(engine_id)
        except (TypeError, ValueError):
            return ToolResult(ok=False, summary=f"{engine_id!r} is not an engine number.")

        live_error = None
        try:
            return _format(engine_id, _live(engine_id, settings, client), "live")
        except httpx.HTTPStatusError as exc:
            # A 404 is the API telling us the engine does not exist; that is an answer,
            # not a transport failure, so do not paper over it with a fixture.
            if exc.response.status_code == 404:
                return ToolResult(
                    ok=False,
                    summary=f"The model service has no engine {engine_id}. FD001 test engines are numbered 1 to 100.",
                    declined=True,
                    detail={"engine_id": engine_id, "transport": "live", "status": 404},
                )
            live_error = f"HTTP {exc.response.status_code}"
        except Exception as exc:
            live_error = type(exc).__name__

        path = _fixture_path(settings, engine_id)
        if not path.exists():
            return ToolResult(
                ok=False,
                summary=(
                    f"No remaining-life prediction is available for engine {engine_id}: the model "
                    f"service could not be reached ({live_error}) and no recorded response exists. "
                    "I will not estimate a remaining life figure."
                ),
                detail={"engine_id": engine_id, "transport": "unavailable", "live_error": live_error},
            )

        result = _format(engine_id, json.loads(path.read_text(encoding="utf-8")), "fixture")
        result.detail["live_error"] = live_error
        result.summary += f" The live service was unreachable ({live_error})."
        return result

    return Tool(
        name="predict_rul",
        description=DESCRIPTION,
        parameters=obj(
            {"engine_id": {"type": "integer", "description": "The engine number, 1 to 100."}},
            ["engine_id"],
        ),
        run=run,
    )
