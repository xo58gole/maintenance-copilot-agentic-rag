"""The only module in the package that talks to a language model.

Everything funnels through ``LLMClient`` so that three things are possible at
once: the real agent runs on Ollama, the whole test suite runs on ``FakeLLM``
with no model installed, and the API can detect a missing Ollama and fall back
to its degraded path instead of raising.
"""

from __future__ import annotations

import json
import zlib
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

import httpx

from .config import Settings


@dataclass
class ToolCall:
    name: str
    arguments: dict


@dataclass
class ChatReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


@runtime_checkable
class LLMClient(Protocol):
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ChatReply: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _parse_tool_calls(message: dict) -> list[ToolCall]:
    calls = []
    for call in message.get("tool_calls") or []:
        fn = call.get("function", {})
        args = fn.get("arguments", {})
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {"_unparsed": args}
        calls.append(ToolCall(name=fn.get("name", ""), arguments=args if isinstance(args, dict) else {}))
    return calls


class OllamaClient:
    """Talks to a local Ollama server over HTTP."""

    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        self.settings = settings
        self._http = http or httpx.Client(base_url=settings.ollama_url, timeout=600.0)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ChatReply:
        body: dict = {
            "model": self.settings.gen_model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": 0, "num_predict": self.settings.num_predict},
        }
        if tools:
            body["tools"] = tools
        # Deliberately no `think` flag. Measured on qwen3:4b, passing think=false
        # does not stop the reasoning, it just moves it into `content`, where it
        # becomes part of the answer. Left alone, Ollama keeps reasoning in a
        # separate `thinking` field and `content` stays clean, so that is what we
        # read and the thinking is discarded.
        data = self._http.post("/api/chat", json=body).raise_for_status().json()
        message = data.get("message", {}) or {}
        return ChatReply(text=message.get("content", "") or "", tool_calls=_parse_tool_calls(message), raw=data)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        data = (
            self._http.post("/api/embed", json={"model": self.settings.embed_model, "input": texts})
            .raise_for_status()
            .json()
        )
        return data["embeddings"]


class FakeLLM:
    """Replays scripted replies. Used by every test and by nothing in production.

    Embeddings are deterministic pseudo-vectors derived from the text, so dense
    retrieval can be exercised without pulling an embedding model.
    """

    def __init__(self, script: list[ChatReply] | None = None, dim: int = 32, repeat_last: bool = False) -> None:
        self.script = list(script or [])
        self.dim = dim
        self.repeat_last = repeat_last
        self.calls: list[tuple[list[dict], list[dict] | None]] = []

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ChatReply:
        self.calls.append((messages, tools))
        assert self.script, "FakeLLM script is exhausted: the code under test made more LLM calls than expected"
        return self.script[0] if self.repeat_last and len(self.script) == 1 else self.script.pop(0)

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for token in text.lower().split():
                # crc32, not hash(): Python's string hash is salted per process, which
                # would make these vectors differ between runs.
                vec[zlib.crc32(token.encode()) % self.dim] += 1.0
            norm = sum(v * v for v in vec) ** 0.5 or 1.0
            out.append([v / norm for v in vec])
        return out


def ollama_available(settings: Settings, timeout: float = 1.0) -> bool:
    """True when an Ollama server answers on the configured URL."""
    try:
        httpx.get(f"{settings.ollama_url}/api/tags", timeout=timeout).raise_for_status()
        return True
    except Exception:
        return False
