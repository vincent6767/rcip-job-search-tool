import json

import pytest

from rcip import llm_client
from rcip.scoring import skills_fit
from rcip.scoring.skills_fit import SkillsFitError, score_skills_fit


class FakeTextBlock:
    def __init__(self, text):
        self.type = "text"
        self.text = text


class FakeResponse:
    def __init__(self, content, stop_reason="end_turn"):
        self.content = content
        self.stop_reason = stop_reason


class FakeMessages:
    def __init__(self, response=None, exception=None):
        self._response = response
        self._exception = exception
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        if self._exception:
            raise self._exception
        return self._response


class FakeClient:
    def __init__(self, response=None, exception=None):
        self.messages = FakeMessages(response, exception)


def _patch_client(monkeypatch, fake_client):
    monkeypatch.setattr(skills_fit, "get_client", lambda: fake_client)


def test_score_skills_fit_success(monkeypatch):
    body = json.dumps({"score": 82, "rationale": "Strong overlap in program management skills."})
    fake_client = FakeClient(response=FakeResponse([FakeTextBlock(body)]))
    _patch_client(monkeypatch, fake_client)

    score, rationale = score_skills_fit("resume text", "Technical Program Manager", "job description")
    assert score == 82.0
    assert "program management" in rationale
    assert fake_client.messages.calls == 1


def test_score_skills_fit_clamps_out_of_range_score(monkeypatch):
    body = json.dumps({"score": 150, "rationale": "Perfect match."})
    fake_client = FakeClient(response=FakeResponse([FakeTextBlock(body)]))
    _patch_client(monkeypatch, fake_client)

    score, _ = score_skills_fit("resume text", "TPM", "jd")
    assert score == 100.0


def test_score_skills_fit_invalid_json_raises(monkeypatch):
    fake_client = FakeClient(response=FakeResponse([FakeTextBlock("not json")]))
    _patch_client(monkeypatch, fake_client)

    with pytest.raises(SkillsFitError, match="not valid JSON"):
        score_skills_fit("resume text", "TPM", "jd")


def test_score_skills_fit_refusal_raises(monkeypatch):
    fake_client = FakeClient(response=FakeResponse([], stop_reason="refusal"))
    _patch_client(monkeypatch, fake_client)

    with pytest.raises(SkillsFitError, match="refused"):
        score_skills_fit("resume text", "TPM", "jd")


def test_score_skills_fit_api_exception_raises(monkeypatch):
    fake_client = FakeClient(exception=RuntimeError("connection reset"))
    _patch_client(monkeypatch, fake_client)

    with pytest.raises(SkillsFitError, match="API call failed"):
        score_skills_fit("resume text", "TPM", "jd")


def test_score_skills_fit_missing_text_block_raises(monkeypatch):
    fake_client = FakeClient(response=FakeResponse([]))
    _patch_client(monkeypatch, fake_client)

    with pytest.raises(SkillsFitError, match="no text content"):
        score_skills_fit("resume text", "TPM", "jd")


def test_get_client_raises_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(llm_client.MissingApiKeyError):
        llm_client.get_client()


def test_get_model_defaults_and_is_overridable(monkeypatch):
    monkeypatch.delenv("RCIP_SKILLS_FIT_MODEL", raising=False)
    assert llm_client.get_model() == llm_client.DEFAULT_MODEL

    monkeypatch.setenv("RCIP_SKILLS_FIT_MODEL", "claude-opus-4-8")
    assert llm_client.get_model() == "claude-opus-4-8"
