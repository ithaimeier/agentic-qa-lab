"""The model boundary: one small protocol, a Claude implementation and a scripted fake.

Everything that talks to an LLM (the exploring agent, the finding verifier, the bench
matcher, the faithfulness judge) depends on `ChatModel`, so the whole loop is unit
tested with `ScriptedModel` and no network.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

import anthropic
from anthropic.types.beta import BetaMessage, BetaTextBlock, BetaToolUseBlock
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ModelError(RuntimeError):
    """The model returned something the caller cannot use (refusal, truncation, no output)."""


class QuotaExhausted(ModelError):
    """The provider's quota is used up for hours (a daily free-tier limit): retrying now cannot help."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read + other.cache_read,
            self.cache_write + other.cache_write,
        )


@dataclass
class Turn:
    """One assistant response. `assistant_content` is appended to the history unchanged."""

    assistant_content: list[Any]
    tool_calls: list[ToolCall]
    text: str
    stop_reason: str
    usage: Usage = field(default_factory=Usage)


class ChatModel(Protocol):
    model: str

    def turn(self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Turn: ...

    def structured(self, *, system: str, prompt: str, schema: type[T]) -> tuple[T, Usage]: ...

    # Plain text, for answers that hold code: models copy code less exactly inside JSON strings.
    def complete(self, *, system: str, prompt: str) -> tuple[str, Usage]: ...


def _usage(raw: Any) -> Usage:
    return Usage(
        input_tokens=raw.input_tokens or 0,
        output_tokens=raw.output_tokens or 0,
        cache_read=getattr(raw, "cache_read_input_tokens", 0) or 0,
        cache_write=getattr(raw, "cache_creation_input_tokens", 0) or 0,
    )


class ClaudeModel:
    """Claude via the Messages API.

    - Thinking is adaptive (always on for this model); `effort` sets its depth.
    - `fallbacks="default"` lets the API re-run a declined request on Anthropic's
      recommended fallback model instead of returning a refusal.
    - Automatic prompt caching: the system prompt, tool list and growing history are a
      stable prefix, so each agent step pays full price only for what is new.
    """

    def __init__(self, model: str, effort: str = "medium", client: anthropic.Anthropic | None = None) -> None:
        self.model = model
        self.effort = effort
        self._client = client or anthropic.Anthropic()

    def _create(self, **params: Any) -> BetaMessage:
        # Request dicts are built here from plain data; the SDK's TypedDict overloads add
        # nothing at this boundary, so the call goes through one untyped seam.
        response: BetaMessage = self._client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            **params,
        )
        return response

    def turn(self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Turn:
        response = self._create(
            system=system,
            messages=messages,
            tools=tools,
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},
        )
        if response.stop_reason == "refusal":
            raise ModelError(f"model declined: {response.stop_details}")
        if response.stop_reason == "max_tokens":
            raise ModelError("model response was truncated at max_tokens")
        calls = [
            ToolCall(block.id, block.name, dict(block.input))
            for block in response.content
            if isinstance(block, BetaToolUseBlock)
        ]
        text = "\n".join(block.text for block in response.content if isinstance(block, BetaTextBlock))
        return Turn(list(response.content), calls, text, response.stop_reason or "", _usage(response.usage))

    def structured(self, *, system: str, prompt: str, schema: type[T]) -> tuple[T, Usage]:
        response = self._create(
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": schema.model_json_schema()},
            },
        )
        if response.stop_reason in ("refusal", "max_tokens"):
            raise ModelError(f"no structured output: stop_reason={response.stop_reason}")
        text = next((block.text for block in response.content if isinstance(block, BetaTextBlock)), None)
        if text is None:
            raise ModelError("structured request returned no text block")
        return schema.model_validate_json(text), _usage(response.usage)

    def complete(self, *, system: str, prompt: str) -> tuple[str, Usage]:
        response = self._create(
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": self.effort},
        )
        if response.stop_reason in ("refusal", "max_tokens"):
            raise ModelError(f"no answer: stop_reason={response.stop_reason}")
        text = "\n".join(block.text for block in response.content if isinstance(block, BetaTextBlock))
        if not text:
            raise ModelError("request returned no text")
        return text, _usage(response.usage)


ScriptedReply = Callable[[str, type[BaseModel]], BaseModel]
ScriptedText = Callable[[str], str]


class ScriptedModel:
    """A deterministic stand-in for tests: replays prepared turns and structured replies."""

    model = "scripted"

    def __init__(
        self,
        turns: Iterable[list[ToolCall] | str] = (),
        structured_reply: ScriptedReply | None = None,
        text_reply: ScriptedText | None = None,
    ) -> None:
        self._turns = list(turns)
        self._structured_reply = structured_reply
        self._text_reply = text_reply
        self.requests: list[list[dict[str, Any]]] = []
        self.prompts: list[str] = []
        self.system = ""
        self.tool_names: list[str] = []

    def turn(self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Turn:
        self.requests.append(json.loads(json.dumps(messages, default=str)))
        self.system, self.tool_names = system, [tool["name"] for tool in tools]
        if not self._turns:
            return Turn([{"type": "text", "text": "done"}], [], "done", "end_turn", Usage(10, 1))
        step = self._turns.pop(0)
        if isinstance(step, str):
            return Turn([{"type": "text", "text": step}], [], step, "end_turn", Usage(10, 1))
        content = [
            {"type": "tool_use", "id": call.id, "name": call.name, "input": call.input} for call in step
        ]
        return Turn(content, step, "", "tool_use", Usage(100, 10))

    def structured(self, *, system: str, prompt: str, schema: type[T]) -> tuple[T, Usage]:
        if self._structured_reply is None:
            raise ModelError("ScriptedModel has no structured reply configured")
        self.prompts.append(prompt)
        result = self._structured_reply(prompt, schema)
        if not isinstance(result, schema):
            raise ModelError(f"scripted reply is {type(result).__name__}, expected {schema.__name__}")
        return result, Usage(50, 5)

    def complete(self, *, system: str, prompt: str) -> tuple[str, Usage]:
        if self._text_reply is None:
            raise ModelError("ScriptedModel has no text reply configured")
        self.prompts.append(prompt)
        return self._text_reply(prompt), Usage(50, 5)
