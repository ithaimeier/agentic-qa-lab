from __future__ import annotations

import httpx
import pytest

from qa_lab.evals.runner import UNAVAILABLE_RETRIES, SummaryClient


def _client(statuses: list[int]) -> tuple[SummaryClient, list[int]]:
    served: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        status = statuses[min(len(served), len(statuses) - 1)]
        served.append(status)
        body = {"model": "m", "summary": "s"} if status == 200 else {"error": "Summary unavailable"}
        return httpx.Response(status, json=body, headers={"x-summary-prompt": "v1"})

    client = SummaryClient("http://shop.test", transport=httpx.MockTransport(handler))
    client.pause_s = 0
    return client, served


def test_a_capacity_error_is_retried_and_the_source_recorded() -> None:
    client, served = _client([502, 503, 200])
    assert client.summary("prod-1", fresh=True)["summary"] == "s"
    assert served == [502, 503, 200]
    assert client.sources == {("m", "v1")}


def test_a_lasting_outage_still_fails() -> None:
    client, served = _client([502])
    with pytest.raises(httpx.HTTPStatusError):
        client.summary("prod-1")
    assert len(served) == UNAVAILABLE_RETRIES + 1


def test_a_client_error_is_not_retried() -> None:
    client, served = _client([404])
    with pytest.raises(httpx.HTTPStatusError):
        client.summary("prod-9")
    assert served == [404]
