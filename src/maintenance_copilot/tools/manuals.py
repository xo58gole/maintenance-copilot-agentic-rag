"""Tool 1: search the maintenance manuals."""

from __future__ import annotations

from ..llm import LLMClient
from ..retrieval import Retriever
from . import Evidence, Tool, ToolResult, obj

MAX_EXCERPT = 700

DESCRIPTION = (
    "Search the maintenance manuals and work instructions for a procedure, a limit, or an "
    "explanation. Use this for anything a document would say: how to inspect something, what "
    "a sensor measures, when to raise a ticket, what a priority level means. Returns passages "
    "with the document, chapter and page they came from."
)


def make_tool(retriever: Retriever, client: LLMClient | None = None) -> Tool:
    def run(query: str, k: int | None = None) -> ToolResult:
        query = (query or "").strip()
        if not query:
            return ToolResult(ok=False, summary="No search query was given.")
        hits = retriever.search(query, k=k, client=client)
        if not hits:
            return ToolResult(
                ok=True,
                summary=f"No passage in the manuals matched {query!r}. The manuals do not appear to cover this.",
                detail={"query": query, "hits": 0, "dense": retriever.dense_available and client is not None},
            )
        evidence = [Evidence(citation=h.citation, text=h.chunk.text[:MAX_EXCERPT]) for h in hits]
        return ToolResult(
            ok=True,
            summary=f"Found {len(hits)} passage(s) for {query!r}.",
            evidence=evidence,
            detail={
                "query": query,
                "hits": len(hits),
                "dense": retriever.dense_available and client is not None,
                "pages": [h.chunk.page_key for h in hits],
                "ranks": [{"bm25": h.bm25_rank, "dense": h.dense_rank, "score": round(h.score, 5)} for h in hits],
            },
        )

    return Tool(
        name="search_manuals",
        description=DESCRIPTION,
        parameters=obj(
            {
                "query": {"type": "string", "description": "What to look for, in the technician's own words."},
                "k": {"type": "integer", "description": "How many passages to return. Default 5."},
            },
            ["query"],
        ),
        run=run,
    )
