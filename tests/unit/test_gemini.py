"""The Gemini adapter: history translation, tool calls, structured output and retries, offline."""

from __future__ import annotations

from typing import Any

import httpx
import httpx2
import pytest
from google.genai import errors, types
from pydantic import BaseModel

from qa_lab import gemini
from qa_lab.gemini import GeminiModel, make_model
from qa_lab.llm import ClaudeModel, ModelError, QuotaExhausted


class Verdict(BaseModel):
    ok: bool


def _response(
    *parts: types.Part, finish: types.FinishReason = types.FinishReason.STOP
) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(content=types.Content(role="model", parts=list(parts)), finish_reason=finish)
        ],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100,
            cached_content_token_count=40,
            candidates_token_count=10,
            thoughts_token_count=5,
        ),
    )


class FakeModels:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, *, model: str, contents: Any, config: types.GenerateContentConfig) -> Any:
        self.calls.append({"model": model, "contents": contents, "config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeClient:
    def __init__(self, outcomes: list[Any]) -> None:
        self.models = FakeModels(outcomes)


def _model(outcomes: list[Any]) -> tuple[GeminiModel, FakeModels]:
    client = FakeClient(outcomes)
    return GeminiModel("gemini-test", client=client), client.models  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gemini.time, "sleep", lambda _s: None)


TOOLS = [
    {
        "name": "navigate",
        "description": "Open a path.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    }
]


def test_tool_call_turn_keeps_native_content_and_ids() -> None:
    signed = types.Part(
        function_call=types.FunctionCall(name="navigate", args={"path": "/cart"}), thought_signature=b"sig"
    )
    model, calls = _model([_response(signed)])

    turn = model.turn(system="sys", messages=[{"role": "user", "content": "go"}], tools=TOOLS)

    assert [(c.name, c.input) for c in turn.tool_calls] == [("navigate", {"path": "/cart"})]
    assert turn.tool_calls[0].id == "call_0"
    assert turn.stop_reason == "tool_use"
    native = turn.assistant_content[0]
    assert native.parts[0].thought_signature == b"sig"
    assert native.parts[0].function_call.id == "call_0"
    assert (turn.usage.input_tokens, turn.usage.cache_read, turn.usage.output_tokens) == (60, 40, 15)
    declaration = calls.calls[0]["config"].tools[0].function_declarations[0]
    assert declaration.name == "navigate"
    assert declaration.parameters_json_schema == TOOLS[0]["input_schema"]


def test_history_is_translated_with_function_responses() -> None:
    call = types.Part(function_call=types.FunctionCall(id="c1", name="navigate", args={"path": "/"}))
    assistant = types.Content(role="model", parts=[call])
    messages = [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": [assistant]},
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": "No such page", "is_error": True}
            ],
        },
    ]
    model, calls = _model([_response(types.Part(text="done"))])

    turn = model.turn(system="sys", messages=messages, tools=TOOLS)

    sent = calls.calls[0]["contents"]
    assert sent[1] is assistant
    response = sent[2].parts[0].function_response
    assert (response.id, response.name, response.response) == ("c1", "navigate", {"error": "No such page"})
    assert turn.tool_calls == [] and turn.text == "done" and turn.stop_reason == "end_turn"


def test_structured_output_is_validated_against_the_schema() -> None:
    model, calls = _model([_response(types.Part(text='{"ok": true}'))])

    verdict, _usage = model.structured(system="sys", prompt="judge", schema=Verdict)

    assert verdict == Verdict(ok=True)
    assert calls.calls[0]["config"].response_json_schema == Verdict.model_json_schema()


def test_capacity_errors_and_dropped_connections_are_retried() -> None:
    busy = errors.ServerError(
        503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}}
    )
    model, calls = _model(
        [
            busy,
            httpx.ReadTimeout("slow"),
            httpx2.ReadTimeout("slow, from the httpx2 fork the SDK uses"),
            _response(types.Part(text='{"ok": false}')),
        ]
    )

    verdict, _ = model.structured(system="sys", prompt="judge", schema=Verdict)

    assert verdict.ok is False
    assert len(calls.calls) == 4


def _rate_limited(quota_id: str, delay: str) -> errors.ClientError:
    return errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "You exceeded your current quota",
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {"violations": [{"quotaId": quota_id, "quotaValue": "500"}]},
                    {"retryDelay": delay},
                ],
            }
        },
    )


def test_a_per_minute_limit_waits_the_delay_the_server_asks_for(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []
    monkeypatch.setattr(gemini.time, "sleep", slept.append)
    model, calls = _model(
        [
            _rate_limited("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "20s"),
            _response(types.Part(text='{"ok": true}')),
        ]
    )

    verdict, _ = model.structured(system="sys", prompt="judge", schema=Verdict)

    assert verdict.ok is True
    assert slept == [21.0]
    assert len(calls.calls) == 2


def test_a_used_up_daily_quota_fails_fast_instead_of_sleeping_for_hours(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slept: list[float] = []
    monkeypatch.setattr(gemini.time, "sleep", slept.append)
    model, calls = _model([_rate_limited("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "66135s")])

    with pytest.raises(QuotaExhausted, match="daily quota used up; it resets in about 18h"):
        model.structured(system="sys", prompt="judge", schema=Verdict)
    assert slept == []
    assert len(calls.calls) == 1


def test_client_errors_fail_fast() -> None:
    bad = errors.ClientError(
        400, {"error": {"code": 400, "message": "bad schema", "status": "INVALID_ARGUMENT"}}
    )
    model, calls = _model([bad])

    with pytest.raises(ModelError, match="400"):
        model.structured(system="sys", prompt="judge", schema=Verdict)
    assert len(calls.calls) == 1


def test_truncated_response_is_an_error() -> None:
    model, _ = _model([_response(types.Part(text="{"), finish=types.FinishReason.MAX_TOKENS)])

    with pytest.raises(ModelError, match="truncated"):
        model.structured(system="sys", prompt="judge", schema=Verdict)


def test_make_model_picks_the_adapter_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    assert isinstance(make_model("gemini-3.5-flash-lite"), GeminiModel)
    assert isinstance(make_model("claude-opus-5-5"), ClaudeModel)
