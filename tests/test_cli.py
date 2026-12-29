import httpx
import pytest

from demomed_risk import cli
from demomed_risk.client import DemoMedClient


@pytest.fixture
def requests_seen(monkeypatch):
    seen = []

    def handle(request):
        seen.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, json={"success": True})
        record = {"patient_id": "P1", "blood_pressure": "150/95", "temperature": 101, "age": 70}
        return httpx.Response(200, json={"data": [record], "pagination": {"total": 1}})

    def fake_client(api_key):
        return DemoMedClient(api_key, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(cli, "DemoMedClient", fake_client)
    monkeypatch.setenv("DEMOMED_API_KEY", "test-key")
    return seen


def test_default_run_never_submits(requests_seen, capsys):
    assert cli.main([]) == 0
    assert requests_seen == [("GET", "/api/patients")]
    assert "nothing submitted" in capsys.readouterr().out


def test_submit_flag_posts_once(requests_seen):
    assert cli.main(["--submit"]) == 0
    assert requests_seen == [("GET", "/api/patients"), ("POST", "/api/submit-assessment")]


def test_missing_key_is_a_clear_error(monkeypatch, capsys):
    monkeypatch.delenv("DEMOMED_API_KEY", raising=False)
    assert cli.main([]) == 2
    assert "DEMOMED_API_KEY" in capsys.readouterr().err
