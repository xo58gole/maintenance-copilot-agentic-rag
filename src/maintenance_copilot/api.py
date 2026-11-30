"""The HTTP surface: /health, /ask, and a small chat page at /.

Port 8010 by default, because project 03's RUL API owns 8000.

Resources (the corpus, the vectors, the database, the model client) are built
once on first use rather than at import, so the module imports cleanly on a
machine where the pipeline has not been run yet and the error arrives as an HTTP
response that says what to run.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from . import __version__
from .agent import ask as agent_ask
from .config import Settings, settings as default_settings
from .corpus import load_chunks
from .llm import LLMClient, OllamaClient, ollama_available
from .retrieval import Retriever
from .tools import Tool
from .tools import manuals as manuals_tool
from .tools import rul as rul_tool
from .tools import sql as sql_tool
from .tools import ticket as ticket_tool

STATIC = Path(__file__).parent / "static"

AUTO = "auto"


class AskRequest(BaseModel):
    question: str = Field(..., max_length=1000)

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be empty")
        return value


def _open_db(settings: Settings):
    """A write handle for tickets and a separate handle for the SQL tool.

    DuckDB refuses a second connection to the same file with a different
    configuration in one process, so in practice the SQL tool gets a cursor on
    the write connection and its statement gate is what keeps it read-only. The
    read-only attempt is kept because it costs nothing and would add real
    defence in depth wherever DuckDB does allow it.
    """
    write = duckdb.connect(str(settings.db_path), read_only=False)
    try:
        read = duckdb.connect(str(settings.db_path), read_only=True)
    except Exception:
        read = write.cursor()
    return write, read


def build_tools(
    settings: Settings,
    client: LLMClient | None,
    read_conn,
    write_conn,
    retriever: Retriever,
) -> list[Tool]:
    return [
        manuals_tool.make_tool(retriever, client),
        sql_tool.make_tool(read_conn, client, settings),
        rul_tool.make_tool(settings),
        ticket_tool.make_tool(write_conn, settings),
    ]


def build_app(
    settings: Settings | None = None,
    client: LLMClient | None | str = AUTO,
    conn=None,
    retriever: Retriever | None = None,
) -> FastAPI:
    settings = settings or default_settings
    app = FastAPI(
        title="Turbofan maintenance copilot",
        version=__version__,
        description="Agentic RAG over maintenance manuals, sensor data and a remaining-life model.",
    )
    state: dict = {}

    def resources() -> dict:
        if state:
            return state
        resolved_client = client
        if resolved_client == AUTO:
            resolved_client = OllamaClient(settings) if ollama_available(settings) else None
        if conn is not None:
            write_conn = read_conn = conn
        else:
            write_conn, read_conn = _open_db(settings)
        built = retriever or Retriever.from_files(settings)
        state.update(
            client=resolved_client,
            read_conn=read_conn,
            write_conn=write_conn,
            retriever=built,
            tools=build_tools(settings, resolved_client, read_conn, write_conn, built),
        )
        return state

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/health")
    def health() -> dict:
        rul_api = False
        try:
            # 5s, not 1s: project 03's API answers its own health check in ~2s from
            # cold, and a short timeout reported a working API as unreachable.
            httpx.get(f"{settings.rul_api_url.rstrip('/')}/health", timeout=5.0).raise_for_status()
            rul_api = True
        except Exception:
            rul_api = False
        chunks = 0
        try:
            chunks = len(load_chunks(settings.corpus_path))
        except Exception:
            chunks = 0
        return {
            "status": "ok",
            "version": __version__,
            "gen_model": settings.gen_model,
            "ollama": ollama_available(settings) if client == AUTO else client is not None,
            "corpus_chunks": chunks,
            "embeddings": Path(settings.embeddings_path).exists(),
            "rul_api": rul_api,
            "rul_api_url": settings.rul_api_url,
        }

    @app.post("/ask")
    def ask(body: AskRequest) -> dict:
        try:
            built = resources()
        except FileNotFoundError as exc:
            raise HTTPException(503, str(exc)) from exc
        answer = agent_ask(body.question, built["tools"], built["client"], settings)
        return {"question": body.question} | answer.to_dict()

    return app


app = build_app()
