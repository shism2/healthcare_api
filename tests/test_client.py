import json

import httpx
import pytest

from demomed_risk.client import MAX_ATTEMPTS, ApiError, DemoMedClient, IncompleteDataError
from demomed_risk.scoring import AlertLists


def documented(ids, total):
    return httpx.Response(
        200, json={"data": [{"patient_id": i} for i in ids], "pagination": {"total": total}}
    )


def alternate(ids, total):
    return httpx.Response(
        200, json={"patients": [{"patient_id": i} for i in ids], "total_records": total}
    )


def rate_limited(headers=None, **body):
    return httpx.Response(429, headers=headers, json=body)


class FakeApi:
    """Replays scripted responses in order and records requests and sleeps."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.sleeps = []
        self.client = DemoMedClient(
            "test-key", transport=httpx.MockTransport(self._handle), sleep=self.sleeps.append
        )

    def _handle(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def fetch_ids(self):
        return [p["patient_id"] for p in self.client.fetch_all_patients()]


def test_follows_pages_across_both_response_shapes():
    api = FakeApi(documented(["A", "B"], 5), alternate(["C", "D"], 5), documented(["E"], 5))
    assert api.fetch_ids() == ["A", "B", "C", "D", "E"]
    assert [r.url.params["page"] for r in api.requests] == ["1", "2", "3"]
    assert {r.headers["x-api-key"] for r in api.requests} == {"test-key"}
    assert api.sleeps == []


@pytest.mark.parametrize(
    ("response", "wait"),
    [
        (rate_limited(retry_after=18), 18),
        (rate_limited(headers={"retry-after": "7"}, retry_after=18), 7),
        (rate_limited(), 0.5),
        (rate_limited(retry_after=9999), 60),
    ],
)
def test_rate_limit_waits_as_long_as_asked(response, wait):
    api = FakeApi(response, documented(["A"], 1))
    assert api.fetch_ids() == ["A"]
    assert api.sleeps == [wait]


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(500),
        httpx.Response(503),
        httpx.ConnectError("connection reset"),
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json={"unexpected": True}),
        httpx.Response(200, json={"data": None, "pagination": {"total": 1}}),
        httpx.Response(200, json=[]),
    ],
)
def test_transient_failure_retries_the_same_page(failure):
    api = FakeApi(documented(["A"], 2), failure, documented(["B"], 2))
    assert api.fetch_ids() == ["A", "B"]
    assert [r.url.params["page"] for r in api.requests] == ["1", "2", "2"]


def test_backs_off_exponentially_then_gives_up():
    api = FakeApi(*[httpx.Response(503) for _ in range(MAX_ATTEMPTS)])
    with pytest.raises(ApiError, match="gave up"):
        api.fetch_ids()
    assert api.sleeps == [0.5, 1, 2, 4, 8, 16, 32]


def test_bad_api_key_fails_immediately():
    api = FakeApi(httpx.Response(401))
    with pytest.raises(ApiError, match="401"):
        api.fetch_ids()
    assert len(api.requests) == 1


@pytest.mark.parametrize(
    "responses",
    [
        [documented(["A"], 3), documented([], 3)],  # pages run out early
        [documented(["A", "B"], 3), documented(["B"], 3)],  # a duplicate hides a missing patient
        [documented(["A", None], 2)],  # a record that cannot be identified
    ],
)
def test_incomplete_data_is_an_error_not_a_partial_result(responses):
    with pytest.raises(IncompleteDataError):
        FakeApi(*responses).fetch_ids()


ALERTS = AlertLists(["A"], ["B"], ["C"])


def test_submit_payload_and_rate_limit_retry():
    api = FakeApi(rate_limited(retry_after=3), httpx.Response(200, json={"success": True}))
    assert api.client.submit(ALERTS) == {"success": True}
    assert api.sleeps == [3]
    assert json.loads(api.requests[-1].content) == {
        "high_risk_patients": ["A"],
        "fever_patients": ["B"],
        "data_quality_issues": ["C"],
    }


def test_submit_is_not_retried_after_a_server_error():
    api = FakeApi(httpx.Response(500))
    with pytest.raises(ApiError):
        api.client.submit(ALERTS)
    assert len(api.requests) == 1
