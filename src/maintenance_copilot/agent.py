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

import json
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
- Put the citation marker at the END of each sentence that uses evidence, like this:
  The predicted remaining life is 15.1 cycles [1].
- If the evidence does not answer the question, say so plainly instead of guessing."""

COMPOSE = """Write the final answer for the technician, using only the numbered evidence below.

Rules:
- At most eight sentences, plain English, no headings, no bullet points.
- Put the marker at the END of the sentence it supports, like this:
  The predicted remaining life is 15.1 cycles [1].
  Never begin a sentence with a marker.
- Do not state anything the evidence does not support. Do not add a number that is not in the evidence.
- If the evidence does not answer the question, do not answer it from general knowledge and do
  not answer a nearby question instead. Reply with exactly "{no_answer} " and what is
  missing, on one line, and nothing else.

Question: {question}

Evidence:
{evidence}"""

# Whether the copilot declines when it should is a headline number, and three attempts at
# reading it off the answer's wording all failed: a keyword list scored a correct decline
# as an invention, then scored irrelevant handbook prose as a decline, and then missed
# every decline the model phrased in new words. So the model is asked to say it in one
# fixed form, and the agent converts that into the canonical refusal. A refusal is now
# something the system reports, not something a regex guesses.
NO_ANSWER = "NO ANSWER IN EVIDENCE:"

REFUSAL = "I could not answer that from the sources I can reach: {missing}."


def no_answer(draft: str) -> str | None:
    """What the model says is missing, when it signals the evidence does not answer."""
    if found := re.search(rf"{re.escape(NO_ANSWER)}\s*(.*)", draft or "", re.IGNORECASE):
        return (found.group(1).strip().splitlines() or [""])[0].strip(" .")[:120] or "nothing in the sources covers it"
    return None

# A model that answers correctly but forgets the markers has not failed to find an
# answer, and refusing there is worse than the ungrounded answer the check exists to
# prevent. Measured: llama3.2:3b omitted every marker on a correct manual answer, which
# the enforcer then replaced with a refusal. So ask once, quoting its own draft back.
RECITE = """Your answer was rejected: not one sentence carried a citation marker, so none of it
could be shown to the technician.

Write it again. Keep the same facts and do not add any. Put the marker of the evidence item
each sentence came from at the END of that sentence, like this:
  The predicted remaining life is 15.1 cycles [1].

Your rejected answer:
{draft}"""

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
    refused: bool = False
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
            "refused": self.refused,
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
    dupes: int
    done: list[str]
    pending: dict | None
    schema_error: str | None
    stop_reason: str
    answer: str
    coverage: float
    refused: bool
    dropped: list[str]
    # Declared because LangGraph keeps only the keys its state schema names.
    _started: float


# draft_ticket is the only tool that changes anything outside this process, and a 3B
# model asked "what should I do" reaches for it unprompted: measured, it spent its first
# two calls on draft_ticket and only missed because the arguments failed validation. A
# prompt rule did not stop that, so the tool is simply not offered unless the technician
# asked for a ticket. Two manual questions in the evaluation set mention tickets without
# asking for one ("Can a high priority ticket be deferred?"), which is why the pattern
# wants a request verb next to the noun rather than the noun alone.
# shortcut: a request has to use the word "ticket" or "work order"; widen the pattern if
# real technicians phrase it some other way.
TICKET_REQUEST = re.compile(
    r"\b(raise|raising|draft|drafting|open|create|log|write|issue|file)\b[^.?!]{0,40}"
    r"\b(ticket|work[ -]?order)\b",
    re.IGNORECASE,
)


def offered_tools(question: str, tools: list[Tool]) -> list[Tool]:
    """The tools the model may choose from for this question."""
    if TICKET_REQUEST.search(question or ""):
        return tools
    return [t for t in tools if t.name != "draft_ticket"]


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


# How much of each piece of evidence goes back into the loop, as opposed to into the
# final compose call. Prompt processing dominates latency on a CPU: measured on this
# laptop, feeding full passages back each step grew the prompt past 2,700 tokens and
# pushed a single answer over five minutes. The loop only needs enough to decide what
# to do next; compose gets the fuller text.
OBSERVATION_CHARS = 240


def _evidence_block(evidence: list[dict], chars: int | None = None) -> str:
    if not evidence:
        return "(nothing)"
    return "\n".join(
        f"{e['marker']} {e['citation']} - {e['text'][:chars] if chars else e['text']}" for e in evidence
    )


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
            # A small model will happily call the same tool with the same arguments
            # until it runs out of steps. Measured on llama3.2:3b, this was the
            # single largest cost in the loop: five identical query_sensors calls
            # before it moved on. Refuse the repeat and tell it to move on.
            signature = f"{call['name']}:{json.dumps(coerced, sort_keys=True, default=str)}"
            if signature in state.get("done", []):
                if state.get("dupes", 0) < 1:
                    return {
                        "dupes": state.get("dupes", 0) + 1,
                        "schema_error": (
                            f"you already called {call['name']} with exactly those arguments and its result is "
                            "above. Either call a different tool, or write the final answer now."
                        ),
                        "pending": None,
                    }
                return {"pending": None, "stop_reason": "repeated_tool_call"}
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
                 "tool": call["name"], "declined": result.declined}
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
            observation += "\n" + _evidence_block(new, OBSERVATION_CHARS)
        nudge = (
            " If this answers the question, write the final answer now instead of calling another tool."
            if result.ok and result.evidence
            else ""
        )
        messages = list(state["messages"]) + [
            {"role": "assistant", "content": f"Calling {call['name']} with {call['arguments']}."},
            {"role": "user", "content": f"Result of {call['name']}:\n{observation}{nudge}"},
        ]
        signature = f"{call['name']}:{json.dumps(call['arguments'], sort_keys=True, default=str)}"
        return {
            "trace": trace,
            "evidence": evidence,
            "messages": messages,
            "step": state.get("step", 0) + 1,
            "retries": 0,
            "dupes": 0,
            "done": [*state.get("done", []), signature],
            "pending": None,
            "schema_error": None,
        }

    def compose(state: State) -> dict:
        evidence = state.get("evidence", [])
        allowed = [f"{e['marker']} {e['citation']}" for e in evidence]
        # Every piece of evidence the answer could cite came from a tool reporting that
        # there is nothing there. Whatever the model writes next, this is a refusal.
        all_declined = bool(evidence) and all(e.get("declined") for e in evidence)

        if client is None:
            checked = enforce(template_answer(evidence), allowed)
            return {"answer": checked.text, "coverage": checked.coverage, "dropped": checked.dropped,
                    "refused": all_declined or not evidence}

        prompt = COMPOSE.format(
            question=state["question"], evidence=_evidence_block(evidence), no_answer=NO_ANSWER
        )
        trace = list(state.get("trace", []))
        draft = ""
        for attempt in range(2):
            messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
            if attempt:
                messages.append({"role": "user", "content": RECITE.format(draft=draft)})
            started = time.monotonic()
            reply = client.chat(messages)
            draft = reply.text or draft or state.get("answer") or ""
            # Checked before enforcement: a refusal carries no citation marker by nature,
            # so running it through the enforcer would look like an uncited answer and
            # trigger the retry below.
            if missing := no_answer(draft):
                return {
                    "answer": REFUSAL.format(missing=missing),
                    "coverage": 1.0,
                    "dropped": [],
                    "trace": trace,
                    "refused": True,
                }
            checked = enforce(draft, allowed)
            if checked.coverage or not evidence:
                break
            if not attempt:
                trace.append(
                    TraceStep(
                        step=len(trace) + 1,
                        tool=None,
                        arguments={},
                        result_summary="The first draft carried no citation marker, so it was asked for again.",
                        ok=True,
                        seconds=round(time.monotonic() - started, 3),
                    )
                )
        return {
            "answer": checked.text,
            "coverage": checked.coverage,
            "dropped": checked.dropped,
            "trace": trace,
            # The enforcer having stripped every factual sentence is itself a refusal.
            "refused": all_declined or not checked.coverage,
        }

    def after_plan(state: State) -> str:
        return "compose" if state.get("pending") is None else "validate"

    def after_validate(state: State) -> str:
        if state.get("pending"):
            return "execute"
        return "compose" if state.get("stop_reason") else "plan"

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

    graph = build(offered_tools(question, tools), client, settings)
    state: State = {
        "question": question,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}],
        "trace": [],
        "evidence": [],
        "step": 0,
        "retries": 0,
        "dupes": 0,
        "done": [],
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
        refused=final.get("refused", False),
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
            refused=True,
            seconds=time.monotonic() - started,
        )

    tool_started = time.monotonic()
    result = by_name[name].run(**arguments)
    evidence = [
        {"marker": f"[{i}]", "citation": e.citation, "text": e.text, "tool": name, "declined": result.declined}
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
        refused=result.declined or not checked.coverage,
        dropped_sentences=checked.dropped,
        seconds=time.monotonic() - started,
    )
