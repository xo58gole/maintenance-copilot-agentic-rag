"""What a tool is.

Every tool returns the same shape, and in particular every tool returns its
evidence as (citation, text) pairs. That uniformity is what lets the agent number
citations across several tool calls without knowing anything about the individual
tools, and it is what makes "every claim carries a citation" enforceable rather
than aspirational.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class Evidence:
    citation: str
    text: str


@dataclass
class ToolResult:
    ok: bool
    summary: str
    evidence: list[Evidence] = field(default_factory=list)
    detail: dict = field(default_factory=dict)
    # True when the tool ran correctly and the honest result is "there is nothing here":
    # no matching rows, no passage on the subject, no prediction for that engine, no such
    # column. Distinct from ok=False, which means the tool itself failed. Whether the
    # copilot refuses when it should is a headline number, and reading it off the
    # answer's wording never worked - a keyword list cannot track a model's free prose.
    # This is the system reporting what it actually did.
    declined: bool = False

    @property
    def citations(self) -> list[str]:
        return [e.citation for e in self.evidence]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[..., ToolResult]

    @property
    def schema(self) -> dict:
        """The JSON function schema Ollama expects in its `tools` array."""
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


def obj(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required}
