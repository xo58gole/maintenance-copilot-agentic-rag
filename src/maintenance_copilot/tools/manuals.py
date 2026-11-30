"""Tool 1: search the maintenance manuals."""

from __future__ import annotations

from ..llm import LLMClient
from ..retrieval import Retriever
from . import Evidence, Tool, ToolResult, obj

# Long enough not to cut the sentence that answers the question. Measured: at 420
# characters the passage on oil analysis lost "in parts per million (PPM) by weight",
# which sat at roughly character 480, and the copilot then reported that the units were
# not specified. The loop sees a much shorter form (agent.OBSERVATION_CHARS); this
# length is what the final compose step reads.
MAX_EXCERPT = 800

DESCRIPTION = (
    "Search the maintenance manuals and work instructions. Use this whenever the answer is "
    "something a document says: how to carry out or inspect something, what a term or programme "
    "means, what a limit or threshold is, what units something is measured in, when to raise a "
    "ticket, what a priority level means, what a procedure requires. This is the right tool for "
    "any 'what does X mean', 'what does the manual say', 'how do I' or 'what is the limit' "
    "question. Returns passages with the document, chapter and page they came from."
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
                declined=True,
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
