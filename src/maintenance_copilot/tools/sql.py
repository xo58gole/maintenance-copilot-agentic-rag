"""Tool 2: answer questions about sensor readings and the maintenance log with SQL.

The model writes the SQL; this module decides whether it is allowed to run. The
gate is lexical and deliberately strict, because a model that has read a
technician's free text is an untrusted source of SQL: one statement, SELECT only,
no attach, no copy, no DDL, and a row cap on every query.
"""

from __future__ import annotations

import re

from ..config import Settings
from ..db import SCHEMA_DESCRIPTION
from ..llm import LLMClient
from . import Evidence, Tool, ToolResult, obj

DESCRIPTION = (
    "Run a database query about THIS fleet's recorded numbers: how many cycles an engine has "
    "run, a sensor's recorded values for an engine, which engines are worst, how many engines "
    "meet a condition, and what maintenance work is already logged. Use it only when the answer "
    "is a number, a count, a comparison or a list of rows from the fleet's own records. "
    "Do NOT use it to ask what a procedure, manual, handbook or work instruction says, what a "
    "term means, or how to do a job - use search_manuals for those. Ask in plain English; the "
    "tool writes and runs the SQL and returns the statement it used."
)

FORBIDDEN = {
    "attach", "detach", "copy", "install", "load", "pragma", "insert", "update", "delete",
    "drop", "create", "alter", "truncate", "replace", "export", "import", "outfile",
    "call", "set", "reset", "checkpoint", "vacuum", "grant", "revoke",
}

PROMPT = f"""You translate a maintenance technician's question into one DuckDB SELECT statement.

{SCHEMA_DESCRIPTION}

Rules:
- Reply with the SQL statement only. No explanation, no markdown fence.
- One SELECT (or WITH ... SELECT) statement. Never modify data.
- Always restrict to the engine the question is about, when it names one.

Examples:
Q: how many cycles has engine 31 run?
A: select total_cycles from engines where engine_id = 31

Q: how has the exhaust gas temperature changed on engine 31?
A: select cycle, sensor_4 from readings where engine_id = 31 order by cycle

Q: which five engines have the least life left?
A: select engine_id, true_rul from engines order by true_rul asc limit 5

Q: what work has been done on engine 31?
A: select cycle, entry_date, action, finding from maintenance_log where engine_id = 31 order by cycle
"""


class UnsafeSQL(Exception):
    """The generated SQL was refused before it reached the database."""


def _strip_literals(sql: str) -> str:
    return re.sub(r"'[^']*'|\"[^\"]*\"", "''", sql)


def validate(statement: str, row_cap: int = 50) -> str:
    """Return a safe, capped statement, or raise UnsafeSQL."""
    sql = (statement or "").strip().rstrip(";").strip()
    if not sql:
        raise UnsafeSQL("empty statement")

    bare = _strip_literals(sql)
    if ";" in bare:
        raise UnsafeSQL("more than one statement")

    words = set(re.findall(r"[a-z_]+", bare.lower()))
    if first := re.match(r"\s*([a-z]+)", sql.lower()):
        if first.group(1) not in {"select", "with"}:
            raise UnsafeSQL(f"must start with SELECT or WITH, got {first.group(1).upper()}")
    else:
        raise UnsafeSQL("no leading keyword")
    if forbidden := words & FORBIDDEN:
        raise UnsafeSQL(f"forbidden keyword: {', '.join(sorted(forbidden))}")

    if not re.search(r"\blimit\b", bare.lower()):
        sql = f"{sql} limit {row_cap}"
    return sql


def extract_sql(reply: str) -> str:
    """Pull the statement out of a model reply that may be fenced or chatty."""
    if fenced := re.search(r"```(?:sql)?\s*(.+?)```", reply, re.DOTALL | re.IGNORECASE):
        reply = fenced.group(1)
    if found := re.search(r"\b(with|select)\b.*", reply, re.DOTALL | re.IGNORECASE):
        return found.group(0).strip()
    return reply.strip()


def fallback_sql(question: str) -> str | None:
    """A question-to-SQL path for when no language model is available.

    shortcut: handles only "... engine N ..." questions, which is what the degraded
    demo needs. Remove this if a local model is ever made a hard requirement.
    """
    match = re.search(r"\bengine\s+#?(\d+)", question or "", re.IGNORECASE)
    if not match:
        return None
    engine = int(match.group(1))
    return (
        "select e.engine_id, e.total_cycles, e.true_rul, "
        "(select count(*) from maintenance_log m where m.engine_id = e.engine_id) as log_entries "
        f"from engines e where e.engine_id = {engine}"
    )


def make_tool(conn, client: LLMClient | None, settings: Settings) -> Tool:
    def run(question: str) -> ToolResult:
        question = (question or "").strip()
        if not question:
            return ToolResult(ok=False, summary="No question was given.")

        if client is not None:
            reply = client.chat(
                [{"role": "system", "content": PROMPT}, {"role": "user", "content": question}]
            )
            candidate = extract_sql(reply.text)
        else:
            candidate = fallback_sql(question)
            if candidate is None:
                return ToolResult(
                    ok=False,
                    summary="Without a language model I can only answer database questions that name an engine.",
                    detail={"question": question},
                )

        try:
            sql = validate(candidate, settings.sql_row_cap)
        except UnsafeSQL as exc:
            return ToolResult(
                ok=False,
                summary=f"The generated query was refused: {exc}.",
                detail={"question": question, "rejected_sql": candidate, "reason": str(exc)},
            )

        try:
            cursor = conn.sql(sql)
            columns = [d[0] for d in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        except Exception as exc:
            return ToolResult(
                ok=False,
                summary=f"The query failed to run: {type(exc).__name__}.",
                detail={"question": question, "sql": sql, "error": str(exc)[:400]},
            )

        citation = f"SQL: {sql}"
        if not rows:
            return ToolResult(
                ok=True,
                summary="The query ran and returned no rows, so the database has no record matching that question.",
                evidence=[Evidence(citation=citation, text="0 rows returned.")],
                detail={"question": question, "sql": sql, "rows": [], "row_count": 0},
            )

        preview = "; ".join(", ".join(f"{k}={v}" for k, v in row.items()) for row in rows[:10])
        return ToolResult(
            ok=True,
            summary=f"The query returned {len(rows)} row(s).",
            evidence=[Evidence(citation=citation, text=preview[:1500])],
            detail={"question": question, "sql": sql, "rows": rows, "row_count": len(rows)},
        )

    return Tool(
        name="query_sensors",
        description=DESCRIPTION,
        parameters=obj(
            {"question": {"type": "string", "description": "The question to answer from the database, in plain English."}},
            ["question"],
        ),
        run=run,
    )
