from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.conftest import FakeGh
from why_red import __version__
from why_red.cli import app, repo_from_git

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "cases" / "pytest-test-failure-matrix"
runner = CliRunner()


def test_version_flag() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == f"why-red {__version__}"


def test_help_is_cp1252_safe() -> None:
    result = runner.invoke(app, ["--help"])
    assert "Explain why a GitHub Actions run failed" in result.output
    result.output.encode("cp1252")


def test_missing_run_id_is_usage_error() -> None:
    result = runner.invoke(app, [])
    assert result.exit_code == 2
    assert "run id is required" in result.output


def test_fixture_mode_is_offline_and_locates() -> None:
    result = runner.invoke(app, ["--fixture", str(FIXTURE)])
    assert result.exit_code == 0, result.output
    assert "step 6 Test without coverage" in result.output
    assert "why  only failed step in job" in result.output
    assert "log lines " in result.output
    result.output.encode("cp1252")


def test_repo_from_git_parses_common_remotes(tmp_path: Path) -> None:
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for url in (
        "https://github.com/o/r.git",
        "git@github.com:o/r.git",
        "ssh://git@github.com/o/r",
    ):
        subprocess.run(["git", "-C", str(tmp_path), "remote", "rm", "origin"], check=False)
        subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", url], check=True)
        assert repo_from_git(tmp_path) == "o/r", url
    assert repo_from_git(tmp_path / "nope") is None


def test_network_path_uses_gh_and_cache(fake_gh: FakeGh, tmp_path: Path) -> None:
    from tests.test_fetch import _arm

    _arm(fake_gh)
    args = ["42", "-R", "o/r", "--cache-dir", str(tmp_path / "c")]
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    assert "step 2 Test" in first.output
    second = runner.invoke(app, args)
    assert second.output == first.output
    assert sum(c[1].endswith("/logs") for c in fake_gh.calls) == 1
    assert (tmp_path / "c" / "o__r" / "42").is_dir()


def test_gh_error_exits_one(fake_gh: FakeGh) -> None:
    result = runner.invoke(app, ["99", "-R", "o/r", "--no-cache"])
    assert result.exit_code == 1
    assert "HTTP 404" in result.output


def test_cli_json_flag_emits_valid_report_json() -> None:
    import json

    from why_red.models.report import Report

    result = runner.invoke(app, ["--fixture", str(FIXTURE), "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    report = Report.model_validate(data)
    assert report.classification.failure_class.value == "TEST_FAILURE"
    assert report.schema_version == 1
    result.output.encode("cp1252")


def test_cli_markdown_flag_emits_gfm() -> None:
    result = runner.invoke(app, ["--fixture", str(FIXTURE), "--markdown"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("## TEST_FAILURE ")
    assert "| Run | Job | Step | Compression |" in result.output
    assert "```text\n" in result.output
    result.output.encode("cp1252")


def test_cli_json_and_markdown_are_mutually_exclusive() -> None:
    result = runner.invoke(app, ["--fixture", str(FIXTURE), "--json", "--markdown"])
    assert result.exit_code == 2
    assert "mutually exclusive" in result.output


def test_cli_ai_is_off_by_default_and_no_ai_skips_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import urllib.request

    monkeypatch.setenv("WHY_RED_AI_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("WHY_RED_AI_API_KEY", "test-placeholder-key")
    monkeypatch.setenv("WHY_RED_AI_MODEL", "gpt-test")

    def _fail(*args: object, **kwargs: object) -> object:
        raise AssertionError("AI provider must not be called unless --ai is passed")

    monkeypatch.setattr(urllib.request, "urlopen", _fail)

    default_res = runner.invoke(app, ["--fixture", str(FIXTURE), "--json"])
    assert default_res.exit_code == 0, default_res.output
    assert json.loads(default_res.output)["ai"] is None

    no_ai_res = runner.invoke(app, ["--fixture", str(FIXTURE), "--no-ai", "--json"])
    assert no_ai_res.exit_code == 0, no_ai_res.output
    assert json.loads(no_ai_res.output)["ai"] is None


def test_cli_ai_flag_renders_summary_and_degrades_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import urllib.request

    from why_red.models.report import AiSummary

    monkeypatch.setattr(
        "why_red.pipeline.summarize",
        lambda cls, exc: AiSummary(
            model="gpt-test",
            summary="Test failed due to skipped folding.",
            suggested_fix="Inspect test_skipped_folding.",
        ),
    )

    json_res = runner.invoke(app, ["--fixture", str(FIXTURE), "--ai", "--json"])
    assert json_res.exit_code == 0, json_res.output
    data = json.loads(json_res.output)
    assert data["ai"] == {
        "model": "gpt-test",
        "summary": "Test failed due to skipped folding.",
        "suggested_fix": "Inspect test_skipped_folding.",
    }

    md_res = runner.invoke(app, ["--fixture", str(FIXTURE), "--ai", "--markdown"])
    assert md_res.exit_code == 0, md_res.output
    assert "### AI summary (`gpt-test`)" in md_res.output
    assert "Test failed due to skipped folding." in md_res.output

    term_res = runner.invoke(app, ["--fixture", str(FIXTURE), "--ai"])
    assert term_res.exit_code == 0, term_res.output
    assert "AI summary (gpt-test):" in term_res.output
    term_res.output.encode("cp1252")

    # Provider failure still leaves deterministic output intact with exit code 0.
    monkeypatch.setattr("why_red.pipeline.summarize", lambda cls, exc: None)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: None)
    fallback_res = runner.invoke(app, ["--fixture", str(FIXTURE), "--ai", "--json"])
    assert fallback_res.exit_code == 0, fallback_res.output
    fallback_data = json.loads(fallback_res.output)
    assert fallback_data["classification"]["failure_class"] == "TEST_FAILURE"
    assert fallback_data["ai"] is None
