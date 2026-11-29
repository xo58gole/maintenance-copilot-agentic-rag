"""Tool 4: draft a maintenance ticket.

Drafting only. Nothing is sent anywhere, no work-order system is contacted, and
the drafted file says so on its first line. FD001-WI-010 §3 is the rule this
implements: an automated assistant may assemble evidence and propose a priority,
and must state that its output is a draft for human review.
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..config import Settings
from . import Evidence, Tool, ToolResult, obj

PRIORITIES = ("low", "medium", "high")

DESCRIPTION = (
    "Draft a maintenance ticket for one engine. Call this ONLY when the technician has "
    "explicitly asked for a ticket to be raised, drafted, created or opened. Never call it to "
    "answer a question such as 'why is this engine at risk' or 'what should I do' - those are "
    "answered with words, not with a ticket. Never invent the problem or the actions: use what "
    "the technician asked for and what the evidence shows. The ticket is written to a file for a "
    "human to review and is never sent to anyone."
)

HEADER = (
    "DRAFT ONLY - produced by an automated assistant for human review. "
    "Not sent to any work-order system. SYNTHETIC portfolio demonstration."
)


def make_tool(conn, settings: Settings) -> Tool:
    def run(engine_id: int, problem: str, actions: list[str] | str, priority: str = "medium") -> ToolResult:
        try:
            engine_id = int(engine_id)
        except (TypeError, ValueError):
            return ToolResult(ok=False, summary=f"{engine_id!r} is not an engine number.")

        priority = str(priority or "").strip().lower()
        if priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {', '.join(PRIORITIES)}, got {priority!r}")

        problem = (problem or "").strip()
        if not problem:
            return ToolResult(ok=False, summary="A ticket needs a problem description.")

        if isinstance(actions, str):
            actions = [a.strip() for a in actions.split("\n") if a.strip()] or [actions.strip()]
        actions = [str(a).strip() for a in actions if str(a).strip()]
        if not actions:
            return ToolResult(ok=False, summary="A ticket needs at least one requested action.")

        created = datetime.now(timezone.utc)
        ticket_id = f"MC-{engine_id:03d}-{created:%Y%m%d%H%M%S}"
        body = "\n".join(
            [
                f"> {HEADER}",
                "",
                f"# Ticket {ticket_id}",
                "",
                f"- Engine: {engine_id}",
                f"- Priority: {priority}",
                f"- Raised: {created:%Y-%m-%d %H:%M:%S} UTC",
                "",
                "## Problem",
                "",
                problem,
                "",
                "## Requested actions",
                "",
                *[f"{i}. {a}" for i, a in enumerate(actions, start=1)],
                "",
                "## Review",
                "",
                "This draft requires a human to assign, action or close it. Priority rules are in",
                "FD001-WI-009; deferral and release rules are in FD001-WI-010.",
                "",
            ]
        )

        settings.tickets_dir.mkdir(parents=True, exist_ok=True)
        path = settings.tickets_dir / f"{ticket_id}.md"
        path.write_text(body, encoding="utf-8")

        conn.execute(
            "insert into tickets (ticket_id, engine_id, created_at, priority, problem, actions, path) "
            "values (?, ?, ?, ?, ?, ?, ?)",
            [ticket_id, engine_id, created.replace(tzinfo=None), priority, problem, " | ".join(actions), str(path)],
        )

        return ToolResult(
            ok=True,
            summary=f"Drafted ticket {ticket_id} for engine {engine_id} at {priority} priority. It has not been sent.",
            evidence=[
                Evidence(
                    citation=f"Drafted ticket {ticket_id} ({path.name})",
                    text=f"{priority} priority; problem: {problem[:200]}; actions: {'; '.join(actions)}",
                )
            ],
            detail={
                "ticket_id": ticket_id,
                "engine_id": engine_id,
                "priority": priority,
                "actions": actions,
                "path": str(path),
                "sent": False,
            },
        )

    return Tool(
        name="draft_ticket",
        description=DESCRIPTION,
        parameters=obj(
            {
                "engine_id": {"type": "integer", "description": "The engine the ticket is about."},
                "problem": {"type": "string", "description": "What is wrong, with the evidence that shows it."},
                "actions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The maintenance actions being requested.",
                },
                "priority": {"type": "string", "enum": list(PRIORITIES), "description": "low, medium or high."},
            },
            ["engine_id", "problem", "actions"],
        ),
        run=run,
    )
