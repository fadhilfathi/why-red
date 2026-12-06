"""Offline tests for Stage 6 optional AI summary provider."""

from __future__ import annotations

import http.client
import io
import json
import urllib.error
import urllib.request

import pytest

from why_red.ai.provider import build_prompt, summarize
from why_red.models import (
    Classification,
    Conclusion,
    Evidence,
    Excerpt,
    ExcerptLine,
    FailureClass,
    Job,
    Report,
    Run,
    Step,
)
from why_red.pipeline import Loaded, build_report


def _classification() -> Classification:
    return Classification(
        failure_class=FailureClass.TEST_FAILURE,
        confidence=0.9,
        rule_id="pytest.failed_line",
        evidence=[Evidence(line_no=10, text="FAILED tests/test_a.py::test_b - assert 1 == 2")],
        next_checks=["Re-run pytest tests/test_a.py::test_b."],
    )


def _excerpt(lines: list[ExcerptLine] | None = None, total_lines: int = 100) -> Excerpt:
    return Excerpt(
        job_id=1,
        total_lines=total_lines,
        lines=lines
        if lines is not None
        else [
            ExcerptLine(line_no=9, text="running tests"),
            ExcerptLine(
                line_no=10, text="FAILED tests/test_a.py::test_b - assert 1 == 2", highlight=True
            ),
        ],
    )


def _valid_env(**overrides: str) -> dict[str, str]:
    env = {
        "WHY_RED_AI_BASE_URL": "https://api.example.com/v1",
        "WHY_RED_AI_API_KEY": "test-placeholder-key",
        "WHY_RED_AI_MODEL": "gpt-test",
    }
    env.update(overrides)
    return env


class _FakeResponse:
    def __init__(
        self, body: bytes, *, final_url: str = "https://api.example.com/v1/chat/completions"
    ) -> None:
        self._body = body
        self._final_url = final_url

    def read(self) -> bytes:
        return self._body

    def geturl(self) -> str:
        return self._final_url

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_missing_env_degrades_to_none_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail(*args: object, **kwargs: object) -> object:
        raise AssertionError("urlopen must not be called when env is incomplete")

    monkeypatch.setattr(urllib.request, "urlopen", _fail)

    for missing_key in ("WHY_RED_AI_BASE_URL", "WHY_RED_AI_API_KEY", "WHY_RED_AI_MODEL"):
        env = _valid_env()
        del env[missing_key]
        assert summarize(_classification(), _excerpt(), environ=env) is None
        env[missing_key] = "   "
        assert summarize(_classification(), _excerpt(), environ=env) is None


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://api.example.com/v1",
        "http://localhost:8000/v1",
        "file:///etc/passwd",
        "ftp://example.com/v1",
        "https://",
        "not-a-url",
        "",
    ],
)
def test_non_https_base_url_is_rejected_without_network(
    monkeypatch: pytest.MonkeyPatch, bad_url: str
) -> None:
    def _fail(*args: object, **kwargs: object) -> object:
        raise AssertionError(f"urlopen must not be called for URL {bad_url!r}")

    monkeypatch.setattr(urllib.request, "urlopen", _fail)
    env = _valid_env(WHY_RED_AI_BASE_URL=bad_url)
    assert summarize(_classification(), _excerpt(), environ=env) is None


@pytest.mark.parametrize(
    "base_url",
    [
        "https://api.example.com/v1",
        "https://api.example.com/v1/",
        "https://api.example.com/v1/chat/completions",
    ],
)
def test_parses_json_response_and_normalizes_endpoint(
    monkeypatch: pytest.MonkeyPatch, base_url: str
) -> None:
    seen: list[urllib.request.Request] = []

    def _fake_urlopen(req: urllib.request.Request, timeout: float = 0) -> _FakeResponse:
        seen.append(req)
        payload = {
            "model": "gpt-test-resolved",
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "summary": "Assertion 1 == 2 failed in test_b.",
                                "suggested_fix": "Update the expected value in test_b.",
                            }
                        )
                    }
                }
            ],
        }
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    result = summarize(
        _classification(), _excerpt(), environ=_valid_env(WHY_RED_AI_BASE_URL=base_url)
    )

    assert result is not None
    assert result.model == "gpt-test-resolved"
    assert result.summary == "Assertion 1 == 2 failed in test_b."
    assert result.suggested_fix == "Update the expected value in test_b."
    assert len(seen) == 1
    assert seen[0].full_url == "https://api.example.com/v1/chat/completions"
    assert seen[0].get_header("Authorization") == "Bearer test-placeholder-key"


def test_parses_fenced_json_and_plain_text_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    contents = [
        '```json\n{"summary": "Fenced summary.", "suggested_fix": null}\n```',
        "Plain text explanation of the failure.",
    ]

    def _fake_urlopen(req: urllib.request.Request, timeout: float = 0) -> _FakeResponse:
        content = contents.pop(0)
        return _FakeResponse(
            json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")
        )

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    first = summarize(_classification(), _excerpt(), environ=_valid_env())
    assert first is not None
    assert first.model == "gpt-test"
    assert first.summary == "Fenced summary."
    assert first.suggested_fix is None

    second = summarize(_classification(), _excerpt(), environ=_valid_env())
    assert second is not None
    assert second.model == "gpt-test"
    assert second.summary == "Plain text explanation of the failure."
    assert second.suggested_fix is None


def test_prompt_redacts_secrets_from_excerpt() -> None:
    secret = "ghp_" + "abcdefghijklmnopqrstuvwxyz0123456789"
    excerpt = _excerpt(
        lines=[
            ExcerptLine(line_no=1, text=f"token={secret} email=dev@example.com", highlight=True),
        ]
    )
    prompt = build_prompt(_classification(), excerpt)
    assert secret not in prompt
    assert "dev@example.com" not in prompt
    assert "<GITHUB_TOKEN>" in prompt
    assert "<EMAIL>" in prompt


def test_payload_size_bounded_by_excerpt_and_never_sends_full_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_bodies: list[bytes] = []

    def _fake_urlopen(req: urllib.request.Request, timeout: float = 0) -> _FakeResponse:
        assert isinstance(req.data, (bytes, bytearray))
        captured_bodies.append(bytes(req.data))
        return _FakeResponse(
            json.dumps(
                {"choices": [{"message": {"content": '{"summary": "Test failed."}'}}]}
            ).encode("utf-8")
        )

    monkeypatch.setenv("WHY_RED_AI_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("WHY_RED_AI_API_KEY", "test-placeholder-key")
    monkeypatch.setenv("WHY_RED_AI_MODEL", "gpt-test")
    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    noise_lines = [f"2026-12-06T10:00:00.0Z noise line {i:04d} " + ("x" * 60) for i in range(2500)]
    fail_line = "2026-12-06T10:00:01.0Z FAILED tests/test_a.py::test_b - assert 1 == 2"
    full_log = "\n".join([*noise_lines, fail_line]) + "\n"
    run = Run(
        id=1,
        repo="o/r",
        workflow_name="CI",
        run_number=1,
        event="push",
        head_sha="0" * 40,
        conclusion=Conclusion.FAILURE,
        jobs=[
            Job(
                id=10,
                name="test",
                conclusion=Conclusion.FAILURE,
                steps=[Step(number=1, name="pytest", conclusion=Conclusion.FAILURE)],
            )
        ],
    )
    loaded = Loaded(run=run, logs={10: full_log})
    report = build_report(loaded, ai=True)
    assert isinstance(report, Report)
    assert report.ai is not None
    assert len(captured_bodies) == 1

    sent_payload = captured_bodies[0]
    excerpt_text = "\n".join(f"{line.line_no}: {line.text}" for line in report.excerpt.lines)
    # Prompt + JSON envelope overhead is small and independent of full log size.
    assert len(sent_payload) <= len(excerpt_text.encode("utf-8")) + 1024
    assert len(sent_payload) < len(full_log.encode("utf-8")) // 20
    assert b"noise line 0000" not in sent_payload
    assert b"FAILED tests/test_a.py::test_b" in sent_payload


@pytest.mark.parametrize(
    "outcome",
    [
        urllib.error.HTTPError(
            "https://api.example.com/v1/chat/completions",
            500,
            "Internal Server Error",
            http.client.HTTPMessage(),
            io.BytesIO(b"error"),
        ),
        urllib.error.URLError("connection refused"),
        TimeoutError("timed out"),
        http.client.IncompleteRead(b"partial"),
        _FakeResponse(b"\xff\xfe"),
        _FakeResponse(b"not-json"),
        _FakeResponse(b"{}"),
        _FakeResponse(b'{"choices": []}'),
        _FakeResponse(b'{"choices": [{"message": {}}]}'),
        _FakeResponse(b'{"choices": [{"message": {"content": "   "}}]}'),
        _FakeResponse(b'{"choices": [{"message": {"content": "{}"}}]}'),
        _FakeResponse(b'{"choices": [{"message": {"content": "[1, 2]"}}]}'),
        _FakeResponse(
            b'{"choices": [{"message": {"content": "ok"}}]}',
            final_url="http://downgraded.example.com/v1/chat/completions",
        ),
    ],
)
def test_errors_and_bad_payloads_degrade_cleanly_to_none(
    monkeypatch: pytest.MonkeyPatch, outcome: _FakeResponse | Exception
) -> None:
    def _fake_urlopen(req: urllib.request.Request, timeout: float = 0) -> _FakeResponse:
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    assert summarize(_classification(), _excerpt(), environ=_valid_env()) is None
