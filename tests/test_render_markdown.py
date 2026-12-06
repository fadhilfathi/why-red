"""Stage 5 GitHub-Flavored Markdown renderer tests."""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest

from why_red.models import (
    AiSummary,
    Classification,
    Conclusion,
    Evidence,
    Excerpt,
    ExcerptLine,
    FailureClass,
    Location,
    Report,
    Run,
)
from why_red.pipeline import build_report, load_dir
from why_red.render.markdown import render_markdown

CASES = Path(__file__).resolve().parents[1] / "fixtures" / "cases"
SLUGS = sorted(p.name for p in CASES.iterdir() if p.is_dir())


def _sample_report(
    *,
    location: Location | None = None,
    lines: list[ExcerptLine] | None = None,
    total_lines: int = 200,
    next_checks: list[str] | None = None,
    workflow_name: str = "CI",
) -> Report:
    run = Run(
        id=42,
        repo="o/r",
        workflow_name=workflow_name,
        run_number=7,
        event="push",
        head_sha="a" * 40,
        status="completed",
        conclusion=Conclusion.FAILURE,
        html_url="https://github.com/o/r/actions/runs/42",
    )
    loc: Location | None = (
        location
        if location is not None
        else Location(
            job_id=10,
            job_name="test (ubuntu)",
            step_number=3,
            step_name="Run pytest",
            reason="only failed step in job",
            other_failed_steps=[5],
            line_range=(10, 50),
        )
    )
    cls = Classification(
        failure_class=FailureClass.TEST_FAILURE,
        confidence=0.9,
        rule_id="pytest.failed_line",
        evidence=[Evidence(line_no=25, text="FAILED tests/test_a.py::test_b")],
        next_checks=next_checks if next_checks is not None else ["Re-run pytest tests/test_a.py"],
    )
    excerpt_lines = (
        lines
        if lines is not None
        else [
            ExcerptLine(line_no=24, text="before context"),
            ExcerptLine(line_no=25, text="FAILED tests/test_a.py::test_b", highlight=True),
            ExcerptLine(line_no=30, text="after gap"),
        ]
    )
    excerpt = Excerpt(job_id=10, total_lines=total_lines, lines=excerpt_lines)
    return Report(run=run, location=loc, classification=cls, excerpt=excerpt)


def test_markdown_includes_heading_table_excerpt_compression_and_next_steps() -> None:
    out = render_markdown(_sample_report())

    assert out.startswith("## TEST_FAILURE (confidence 0.90)\n")
    assert "| Run | Job | Step | Compression |" in out
    assert "[#7 (42)](https://github.com/o/r/actions/runs/42)" in out
    assert "`test (ubuntu)` (10)" in out
    assert "3. `Run pytest`" in out
    assert "200 lines -> 3 lines (66.7x compression)" in out
    assert "Located: only failed step in job | log lines 10-50 | also failed: steps [5]" in out
    assert "```text\n" in out
    assert "  24 | before context" in out
    assert "  25 > FAILED tests/test_a.py::test_b" in out
    assert "     ... (4 lines omitted)" in out
    assert "### Next steps\n\n- Re-run pytest tests/test_a.py" in out


def test_markdown_fence_expands_beyond_embedded_backticks() -> None:
    report = _sample_report(
        lines=[
            ExcerptLine(line_no=24, text="```python"),
            ExcerptLine(line_no=25, text="assertion failed near ````` fence", highlight=True),
            ExcerptLine(line_no=26, text="```"),
        ]
    )
    out = render_markdown(report)
    assert "``````text\n" in out
    assert "\n``````\n" in out
    # Verify opening and closing fences match and nothing inside matches the fence length.
    fences = re.findall(r"^(`{3,})text\n(.*?)\n\1$", out, flags=re.MULTILINE | re.DOTALL)
    assert len(fences) == 1
    fence_ticks, body = fences[0]
    assert len(fence_ticks) == 6
    assert "```python" in body
    assert "`````" in body


def test_markdown_escapes_table_pipes_and_backticks() -> None:
    loc = Location(
        job_id=10,
        job_name="build | `linux`",
        step_number=2,
        step_name="run | check",
        reason="only failed step in job",
    )
    out = render_markdown(_sample_report(location=loc, workflow_name="CI | Nightly"))
    table_lines = [line for line in out.splitlines() if line.startswith("| ")]
    assert len(table_lines) == 3
    data_row = table_lines[2]
    assert "\\|" in data_row
    # Exactly 5 unescaped pipe delimiters for a 4-column GFM table row.
    unescaped_pipes = re.findall(r"(?<!\\)\|", data_row)
    assert len(unescaped_pipes) == 5


def test_markdown_handles_no_failed_job_and_missing_log() -> None:
    run = Run(
        id=1,
        repo="o/r",
        workflow_name="CI",
        run_number=1,
        event="push",
        head_sha="0" * 40,
        status="completed",
        conclusion=Conclusion.SUCCESS,
    )
    green = Report(
        run=run,
        location=None,
        classification=Classification(failure_class=FailureClass.UNCLASSIFIED, confidence=0.0),
        excerpt=Excerpt(job_id=0, total_lines=0),
    )
    green_out = render_markdown(green)
    assert "no failed job in this run" in green_out
    assert "0 lines -> 0 lines (0.0x compression)" in green_out
    assert "```" not in green_out

    missing_log = _sample_report(lines=[], total_lines=0)
    missing_out = render_markdown(missing_log)
    assert "_(no log excerpt available)_" in missing_out


@pytest.mark.parametrize("slug", SLUGS)
def test_markdown_all_fixtures_are_ascii_cp1252_safe_and_well_formed(slug: str) -> None:
    report = build_report(load_dir(CASES / slug))

    raw_bytes = io.BytesIO()
    cp1252_stream = io.TextIOWrapper(raw_bytes, encoding="cp1252", errors="strict", newline="\n")
    rendered = render_markdown(report, file=cp1252_stream)
    cp1252_stream.flush()

    decoded = raw_bytes.getvalue().decode("cp1252")
    assert decoded == rendered
    assert rendered.isascii(), f"{slug}: non-ASCII leaked into Markdown output"
    assert rendered.startswith(f"## {report.classification.failure_class.value} ")
    assert "compression)" in rendered
    if report.excerpt.lines:
        fences = re.findall(r"^(`{3,})text\n(.*?)\n\1$", rendered, flags=re.MULTILINE | re.DOTALL)
        assert len(fences) == 1, f"{slug}: expected exactly one balanced fenced code block"


def test_markdown_includes_ascii_safe_ai_summary() -> None:
    base = _sample_report()
    with_ai = base.model_copy(
        update={
            "ai": AiSummary(
                model="gpt`test",
                summary="Failure \u2014 assertion mismatch.",
                suggested_fix="Update test \u2714",
            )
        }
    )
    out = render_markdown(with_ai)
    assert out.isascii()
    out.encode("cp1252")
    assert "### AI summary (``gpt`test``)" in out
    assert "Failure ? assertion mismatch." in out
    assert "**Suggested fix:** Update test ?" in out
