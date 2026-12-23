"""Gemini behind the same `ChatModel` protocol as Claude, so every harness runs on either.

The agent loop keeps its history in one provider-neutral shape (a user kickoff string,
assistant turns, lists of `tool_result` dicts). This adapter translates that history into
Gemini `Content` on every request. Assistant turns are stored as the `Content` Gemini
returned, unchanged: its function calls carry thought signatures that must be sent back
as they came.
"""

from __future__ import annotations

import re
import sys
import time
from typing import Any

import httpx
import httpx2
from google import genai
from google.genai import errors, types

from qa_lab.llm import ChatModel, ModelError, QuotaExhausted, T, ToolCall, Turn, Usage

MAX_ATTEMPTS = 6
# A stalled connection otherwise blocks forever; long thinking turns fit well inside this.
REQUEST_TIMEOUT_MS = 120_000
FIRST_RETRY_S = 5.0
# google-genai sends requests with httpx2 when it is installed, a fork of httpx whose
# exceptions are not httpx's: catch both, or a dropped connection fails the whole run.
TRANSPORT_ERRORS = (httpx.TransportError, httpx2.TransportError)
RETRY_DELAY = re.compile(r"retryDelay['\"]?:\s*['\"]?(\d+(?:\.\d+)?)s")
# A per-minute limit asks for seconds; a daily one asks for hours. Waiting that out would
# stall a benchmark overnight, so anything longer than this fails fast instead.
MAX_SERVER_DELAY_S = 300


def _declarations(tools: list[dict[str, Any]]) -> list[types.Tool]:
    return [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name=tool["name"],
                    description=tool["description"],
                    parameters_json_schema=tool["input_schema"],
                )
                for tool in tools
            ]
        )
    ]


def _contents(messages: list[dict[str, Any]]) -> list[types.Content]:
    contents: list[types.Content] = []
    call_names: dict[str, str] = {}
    for message in messages:
        content = message["content"]
        if message["role"] == "assistant":
            native = next(c for c in content if isinstance(c, types.Content))
            for part in native.parts or []:
                if part.function_call and part.function_call.id and part.function_call.name:
                    call_names[part.function_call.id] = part.function_call.name
            contents.append(native)
        elif isinstance(content, str):
            contents.append(types.Content(role="user", parts=[types.Part(text=content)]))
        else:
            parts = [
                types.Part.from_function_response(
                    name=call_names[block["tool_use_id"]],
                    response={"error" if block["is_error"] else "result": block["content"]},
                    id=block["tool_use_id"],
                )
                for block in content
            ]
            contents.append(types.Content(role="user", parts=parts))
    return contents


def _usage(response: types.GenerateContentResponse) -> Usage:
    meta = response.usage_metadata
    if meta is None:
        return Usage()
    cached = meta.cached_content_token_count or 0
    return Usage(
        input_tokens=(meta.prompt_token_count or 0) - cached,
        output_tokens=(meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0),
        cache_read=cached,
    )


class GeminiModel:
    """Gemini via the google-genai SDK, with retries for free-tier rate limits."""

    def __init__(self, model: str, client: genai.Client | None = None) -> None:
        self.model = model
        self._client = client or genai.Client(http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))

    def _generate(self, contents: Any, config: types.GenerateContentConfig) -> types.GenerateContentResponse:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return self._client.models.generate_content(
                    model=self.model, contents=contents, config=config
                )
            except TRANSPORT_ERRORS as error:
                # Timeouts and dropped connections: transient, retried like a rate limit.
                if attempt == MAX_ATTEMPTS:
                    raise ModelError(
                        f"{self.model}: {type(error).__name__} after {attempt} attempts"
                    ) from error
                self._wait(attempt, type(error).__name__, None)
            except errors.APIError as error:
                retryable = error.code == 429 or error.code >= 500
                if not retryable or attempt == MAX_ATTEMPTS:
                    raise ModelError(f"{self.model}: {error.code} {error.message}") from error
                match = RETRY_DELAY.search(str(error))
                server_delay = float(match.group(1)) + 1 if match else None
                if error.code == 429 and ("PerDay" in str(error) or (server_delay or 0) > MAX_SERVER_DELAY_S):
                    hours = f"; it resets in about {server_delay / 3600:.0f}h" if server_delay else ""
                    raise QuotaExhausted(f"{self.model}: daily quota used up{hours}") from error
                self._wait(attempt, f"{error.code} {error.status}", server_delay)
        raise AssertionError("unreachable")

    def _wait(self, attempt: int, reason: str, server_delay: float | None) -> None:
        # Free-tier capacity errors (429, 503, 504) are common; back off and say so.
        delay = server_delay if server_delay is not None else FIRST_RETRY_S * 2 ** (attempt - 1)
        print(f"[{self.model}] {reason}; retry {attempt}/{MAX_ATTEMPTS - 1} in {delay:.0f}s", file=sys.stderr)
        time.sleep(delay)

    def _candidate(self, response: types.GenerateContentResponse) -> types.Content:
        if not response.candidates or response.candidates[0].content is None:
            feedback = response.prompt_feedback
            raise ModelError(f"{self.model} returned no candidate (prompt feedback: {feedback})")
        candidate = response.candidates[0]
        if candidate.finish_reason == types.FinishReason.MAX_TOKENS:
            raise ModelError(f"{self.model} response was truncated at max tokens")
        assert candidate.content is not None
        return candidate.content

    def turn(self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Turn:
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=_declarations(tools),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        response = self._generate(_contents(messages), config)
        content = self._candidate(response)
        parts = content.parts or []
        calls = [
            ToolCall(
                part.function_call.id or f"call_{index}",
                part.function_call.name or "",
                dict(part.function_call.args or {}),
            )
            for index, part in enumerate(parts)
            if part.function_call
        ]
        for part, call in zip((p for p in parts if p.function_call), calls, strict=True):
            assert part.function_call is not None
            part.function_call.id = call.id
        text = "\n".join(part.text for part in parts if part.text and not part.thought)
        stop = "tool_use" if calls else "end_turn"
        return Turn([content], calls, text, stop, _usage(response))

    def structured(self, *, system: str, prompt: str, schema: type[T]) -> tuple[T, Usage]:
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
        )
        response = self._generate(prompt, config)
        content = self._candidate(response)
        text = "".join(part.text for part in content.parts or [] if part.text and not part.thought)
        if not text:
            raise ModelError(f"{self.model} structured request returned no text")
        return schema.model_validate_json(text), _usage(response)

    def complete(self, *, system: str, prompt: str) -> tuple[str, Usage]:
        response = self._generate(prompt, types.GenerateContentConfig(system_instruction=system))
        content = self._candidate(response)
        text = "".join(part.text for part in content.parts or [] if part.text and not part.thought)
        if not text:
            raise ModelError(f"{self.model} returned no text")
        return text, _usage(response)


def make_model(name: str, effort: str = "medium") -> ChatModel:
    """Pick the adapter from the model id, so a model is chosen by name everywhere."""
    if name.startswith("gemini"):
        return GeminiModel(name)
    from qa_lab.llm import ClaudeModel

    return ClaudeModel(name, effort)
