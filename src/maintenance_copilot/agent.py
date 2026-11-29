"""The agent: a LangGraph state graph that chooses tools and cites what it used.

The graph exists because a small local model is unreliable at tool calling, and
the unreliability has to be handled somewhere visible. The route is:

    plan -> validate -> execute -> plan ... -> compose

``validate`` is the interesting node. A tool call naming a tool that does not
exist, or missing a required argument, does not crash and is not silently
dropped: the schema error goes back to the model once, and if the second attempt
is also unusable the graph falls back to a keyword route. Both events are
recorded in the trace and counted in the evaluation, because a system whose
fallback rate is hidden is a system whose real tool-choice accuracy is unknown.

Drafting a ticket is deliberately never reachable from the fallback route: an
action with a side effect should happen because the model decided to do it with
evidence in hand, not because a keyword matched.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from .citations import enforce
from .config import Settings
from .llm import LLMClient
from .tools import Tool, ToolResult

SYSTEM = """You are a maintenance copilot for a fleet of 100 turbofan engines (NASA C-MAPSS FD001).
A maintenance technician asks you a question. You have tools; use them to get facts.

Rules you must follow:
- Never state a number, a risk level or a procedure that did not come from a tool result.
- The only valid source of a risk level or a remaining-life figure is the predict_rul tool.
- Call one tool at a time. Stop calling tools as soon as you have what you need.
- When you are ready, answer in plain English in at most eight sentences.
- End every sentence that uses evidence with its marker, like [1] or [2].
- If the evidence does not answer the question, say so plainly instead of guessing."""

COMPOSE = """Write the final answer for the technician, using only the numbered evidence below.

Rules:
- At most eight sentences, plain English, no headings, no bullet points.
- End every sentence that uses evidence with its marker, like [1].
- Do not state anything the evidence does not support. Do not add a number that is not in the evidence.
- If the evidence does not answer the question, say exactly that.

Question: {question}

Evidence:
{evidence}"""

DEGRADED_NOTE = (
    "Answering without a language model, so the sources are quoted rather than summarised. "
    "Install Ollama and pull the configured model for a written answer."
)

# Keyword routes for the fallback and for the no-model path. Evidence-gathering
# tools only; see the module docstring.
ROUTES: list[tuple[str, tuple[str, ...]]] = [
    ("predict_rul", ("risk", "rul", "remaining life", "remaining useful", "how long", "fail", "failing", "life left")),
    ("query_sensors", ("how many", "how much", "cycles", "log", "history", "sensor", "which engines", "worst",
                       "average", "count", "trend", "reading")),
    ("search_manuals", ("manual", "procedure", "inspect", "inspection", "how do i", "what does", "limit",
                        "priority", "defer", "release", "instruction", "borescope")),
]


@dataclass
class TraceStep:
    step: int
    tool: str | None
    arguments: dict
    result_summary: str
    ok: bool
    retried: bool = False
    fell_back: bool = False
    seconds: float = 0.0


@dataclass
class Answer:
    text: str
    citations: list[str] = field(default_factory=list)
    trace: list[TraceStep] = field(default_factory=list)
    degraded: bool = False
    stop_reason: str = "answered"
    citation_coverage: float = 1.0
    dropped_sentences: list[str] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def tools_used(self) -> list[str]:
        return [s.tool for s in self.trace if s.tool]

    def to_dict(self) -> dict:
        return {
            "answer": self.text,
            "citations": self.citations,
            "trace": [asdict(s) for s in self.trace],
            "degraded": self.degraded,
            "stop_reason": self.stop_reason,
            "citation_coverage": round(self.citation_coverage, 4),
            "dropped_sentences": self.dropped_sentences,
            "seconds": round(self.seconds, 2),
        }


class State(TypedDict, total=False):
    question: str
    messages: list[dict]
    trace: list[TraceStep]
    evidence: list[dict]
    step: int
    retries: int
    pending: dict | None
    schema_error: str | None
    stop_reason: str
    answer: str
    coverage: float
    dropped: list[str]
    # Declared because LangGraph keeps only the keys its state schema names.
    _started: float


def engine_id_in(text: str) -> int | None:
    found = re.search(r"\bengine\s+#?(\d+)", text or "", re.IGNORECASE) or re.search(r"\b(\d{1,3})\b", text or "")
    return int(found.group(1)) if found else None


def deterministic_route(question: str) -> str | None:
    """The tool a keyword match would pick. Used when the model's choice is unusable."""
    text = (question or "").lower()
    for name, keywords in ROUTES:
        if any(word in text for word in keywords):
            if name == "predict_rul" and engine_id_in(text) is None:
                continue
            return name
    return "search_manuals" if text.strip() else None


def _fallback_arguments(name: str, question: str) -> dict | None:
    if name == "search_manuals":
        return {"query": question}
    if name == "query_sensors":
        return {"question": question}
    if name == "predict_rul":
        engine = engine_id_in(question)
        return {"engine_id": engine} if engine is not None else None
    return None


def validate_call(tools: dict[str, Tool], name: str, arguments: Any) -> tuple[dict | None, str | None]:
    """Return (coerced arguments, error). Exactly one of the two is None."""
    if name not in tools:
        return None, f"there is no tool called {name!r}. The tools are: {', '.join(sorted(tools))}."
    if not isinstance(arguments, dict):
        return None, f"the arguments for {name} must be a JSON object, got {type(arguments).__name__}."

    parameters = tools[name].parameters
    properties: dict = parameters.get("properties", {})
    coerced = {k: v for k, v in arguments.items() if k in properties}
    if missing := [k for k in parameters.get("required", []) if coerced.get(k) in (None, "")]:
        return None, f"{name} is missing the required argument(s): {', '.join(missing)}."

    for key, value in list(coerced.items()):
        wanted = properties[key].get("type")
        if wanted == "integer" and not isinstance(value, int):
            try:
                coerced[key] = int(str(value).strip())
            except (TypeError, ValueError):
                return None, f"{name}: {key} must be an integer, got {value!r}."
        elif wanted == "array" and isinstance(value, str):
            coerced[key] = [value]
    return coerced, None


def _evidence_block(evidence: list[dict]) -> str:
    return "\n".join(f"{e['marker']} {e['citation']} - {e['text']}" for e in evidence) or "(nothing)"


def template_answer(evidence: list[dict]) -> str:
    """Compose without a language model: quote each source as its own cited sentence."""
    lines = []
    for item in evidence:
        text = item["text"].strip().rstrip(".")
        lines.append(f"{text} {item['marker']}.")
    return " ".join(lines)


def build(tools: list[Tool], client: LLMClient | None, settings: Settings):
    by_name = {t.name: t for t in tools}
    schemas = [t.schema for t in tools]

    def out_of_budget(state: State, started: float) -> str | None:
        if state.get("step", 0) >= settings.max_steps:
            return "step_cap"
        if time.monotonic() - started >= settings.max_seconds:
            return "time_cap"
        return None

    def plan(state: State) -> dict:
        if reason := out_of_budget(state, state["_started"]):
            return {"stop_reason": reason, "pending": None}
        messages = list(state["messages"])
        if error := state.get("schema_error"):
            messages.append(
                {"role": "user", "content": f"That tool call could not be used: {error} Try again, correctly."}
            )
        reply = client.chat(messages, tools=schemas)
        if not reply.tool_calls:
            return {"answer": reply.text, "pending": None, "stop_reason": "answered", "messages": messages}
        call = reply.tool_calls[0]
        return {
            "pending": {"name": call.name, "arguments": call.arguments},
            "messages": messages,
            "stop_reason": "",
        }

    def validate(state: State) -> dict:
        call = state["pending"]
        coerced, error = validate_call(by_name, call["name"], call["arguments"])
        if error is None:
            return {"pending": {**call, "arguments": coerced}, "schema_error": None}
        if state.get("retries", 0) < 1:
            return {"retries": state.get("retries", 0) + 1, "schema_error": error, "pending": None}
        name = deterministic_route(state["question"])
        arguments = _fallback_arguments(name, state["question"]) if name else None
        if arguments is None:
            return {"pending": None, "schema_error": error, "stop_reason": "no_usable_tool"}
        return {"pending": {"name": name, "arguments": arguments, "fell_back": True}, "schema_error": None}

    def execute(state: State) -> dict:
        call = state["pending"]
        started = time.monotonic()
        try:
            result: ToolResult = by_name[call["name"]].run(**call["arguments"])
        except Exception as exc:  # a tool must never take the whole answer down
            result = ToolResult(ok=False, summary=f"{call['name']} failed: {type(exc).__name__}: {exc}")

        evidence = list(state.get("evidence", []))
        for item in result.evidence:
            evidence.append(
                {"marker": f"[{len(evidence) + 1}]", "citation": item.citation, "text": item.text,
                 "tool": call["name"]}
            )

        trace = list(state.get("trace", []))
        trace.append(
            TraceStep(
                step=len(trace) + 1,
                tool=call["name"],
                arguments=call["arguments"],
                result_summary=result.summary,
                ok=result.ok,
                retried=bool(state.get("retries", 0)) and not call.get("fell_back"),
                fell_back=bool(call.get("fell_back")),
                seconds=round(time.monotonic() - started, 3),
            )
        )

        observation = result.summary
        if result.evidence:
            new = [e for e in evidence if e["tool"] == call["name"]][-len(result.evidence):]
            observation += "\n" + _evidence_block(new)
        messages = list(state["messages"]) + [
            {"role": "assistant", "content": f"Calling {call['name']} with {call['arguments']}."},
            {"role": "user", "content": f"Result of {call['name']}:\n{observation}"},
        ]
        return {
            "trace": trace,
            "evidence": evidence,
            "messages": messages,
            "step": state.get("step", 0) + 1,
            "retries": 0,
            "pending": None,
            "schema_error": None,
        }

    def compose(state: State) -> dict:
        evidence = state.get("evidence", [])
        if client is None:
            draft = template_answer(evidence)
        else:
            reply = client.chat(
                [
                    {"role": "system", "content": SYSTEM},
                    {
                        "role": "user",
                        "content": COMPOSE.format(question=state["question"], evidence=_evidence_block(evidence)),
                    },
                ]
            )
            draft = reply.text or state.get("answer") or ""
        allowed = [f"{e['marker']} {e['citation']}" for e in evidence]
        checked = enforce(draft, allowed)
        return {"answer": checked.text, "coverage": checked.coverage, "dropped": checked.dropped}

    def after_plan(state: State) -> str:
        return "compose" if state.get("pending") is None else "validate"

    def after_validate(state: State) -> str:
        if state.get("pending"):
            return "execute"
        return "compose" if state.get("stop_reason") == "no_usable_tool" else "plan"

    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("validate", validate)
    graph.add_node("execute", execute)
    graph.add_node("compose", compose)
    graph.set_entry_point("plan")
    graph.add_conditional_edges("plan", after_plan, {"validate": "validate", "compose": "compose"})
    graph.add_conditional_edges("validate", after_validate, {"execute": "execute", "plan": "plan", "compose": "compose"})
    graph.add_edge("execute", "plan")
    graph.add_edge("compose", END)
    return graph.compile()


def ask(question: str, tools: list[Tool], client: LLMClient | None, settings: Settings) -> Answer:
    """Answer one question. Never raises for a tool or model failure."""
    question = (question or "").strip()
    started = time.monotonic()

    if client is None:
        return _degraded(question, tools, settings, started)

    graph = build(tools, client, settings)
    state: State = {
        "question": question,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}],
        "trace": [],
        "evidence": [],
        "step": 0,
        "retries": 0,
        "_started": started,
    }
    final = graph.invoke(state, {"recursion_limit": 4 * settings.max_steps + 10})
    return Answer(
        text=final.get("answer", ""),
        citations=[f"{e['marker']} {e['citation']}" for e in final.get("evidence", [])],
        trace=final.get("trace", []),
        degraded=False,
        stop_reason=final.get("stop_reason") or "answered",
        citation_coverage=final.get("coverage", 1.0),
        dropped_sentences=final.get("dropped", []),
        seconds=time.monotonic() - started,
    )


def _degraded(question: str, tools: list[Tool], settings: Settings, started: float) -> Answer:
    """One keyword-routed tool call and a quoted answer, for when there is no model."""
    by_name = {t.name: t for t in tools}
    name = deterministic_route(question)
    arguments = _fallback_arguments(name, question) if name else None
    if not arguments or name not in by_name:
        return Answer(
            text=DEGRADED_NOTE,
            degraded=True,
            stop_reason="no_usable_tool",
            citation_coverage=0.0,
            seconds=time.monotonic() - started,
        )

    tool_started = time.monotonic()
    result = by_name[name].run(**arguments)
    evidence = [
        {"marker": f"[{i}]", "citation": e.citation, "text": e.text, "tool": name}
        for i, e in enumerate(result.evidence, start=1)
    ]
    trace = [
        TraceStep(
            step=1, tool=name, arguments=arguments, result_summary=result.summary, ok=result.ok,
            fell_back=True, seconds=round(time.monotonic() - tool_started, 3),
        )
    ]
    checked = enforce(template_answer(evidence), [f"{e['marker']} {e['citation']}" for e in evidence])
    return Answer(
        text=f"{DEGRADED_NOTE}\n\n{checked.text}",
        citations=[f"{e['marker']} {e['citation']}" for e in evidence],
        trace=trace,
        degraded=True,
        stop_reason="answered",
        citation_coverage=checked.coverage,
        dropped_sentences=checked.dropped,
        seconds=time.monotonic() - started,
    )
