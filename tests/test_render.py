"""Stage 5 terminal renderer tests: required fields, compression ratio, cp1252 /
ASCII safety across every fixture, gap markers, and markup safety."""

from __future__ import annotations

import io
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
from why_red.render.terminal import render_terminal

CASES = Path(__file__).resolve().parents[1] / "fixtures" / "cases"
SLUGS = sorted(p.name for p in CASES.iterdir() if p.is_dir())


def _sample_report(
    *,
    location: Location | None = None,
    lines: list[ExcerptLine] | None = None,
    total_lines: int = 200,
    next_checks: list[str] | None = None,
) -> Report:
    run = Run(
        id=42,
        repo="o/r",
        workflow_name="CI",
        run_number=7,
        event="push",
        head_sha="a" * 40,
        status="completed",
        conclusion=Conclusion.FAILURE,
        html_url="https://github.com/o/r/actions/runs/42",
    )
    if location is None:
        loc: Location | None = Location(
            job_id=10,
            job_name="test (ubuntu)",
            step_number=3,
            step_name="Run pytest",
            reason="only failed step in job",
            other_failed_steps=[5],
            line_range=(10, 50),
        )
    else:
        loc = location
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


def test_render_includes_class_job_step_excerpt_compression_and_next_steps() -> None:
    report = _sample_report()
    out = render_terminal(report, width=100)

    assert "TEST_FAILURE (confidence 0.90)" in out
    assert "job  10 test (ubuntu)" in out
    assert "step 3 Run pytest" in out
    assert "also failed: steps [5]" in out
    assert "25 > FAILED tests/test_a.py::test_b" in out
    assert "... (4 lines omitted)" in out
    assert "200 lines -> 3 lines (66.7x compression)" in out
    assert "Next steps:" in out
    assert "Re-run pytest tests/test_a.py" in out


@pytest.mark.parametrize("slug", SLUGS)
def test_render_into_cp1252_buffer_is_ascii_and_never_raises(slug: str) -> None:
    """Rendering every real fixture (including those with Unicode checkmarks and
    box characters in raw logs) into a strict cp1252 buffer must succeed and
    produce strictly ASCII output."""
    loaded = load_dir(CASES / slug)
    report = build_report(loaded)

    raw_bytes = io.BytesIO()
    cp1252_stream = io.TextIOWrapper(raw_bytes, encoding="cp1252", errors="strict", newline="\n")
    rendered = render_terminal(report, file=cp1252_stream, width=80)
    cp1252_stream.flush()

    decoded = raw_bytes.getvalue().decode("cp1252")
    assert decoded == rendered
    assert decoded.isascii(), f"{slug}: non-ASCII character leaked into terminal render"
    assert "compression)" in decoded


def test_render_handles_no_failed_job_and_missing_log() -> None:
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
    green_out = render_terminal(green)
    assert "no failed job in this run" in green_out
    assert "0 lines -> 0 lines (0.0x compression)" in green_out

    missing_log = _sample_report(lines=[], total_lines=0)
    missing_out = render_terminal(missing_log)
    assert "(no log excerpt available)" in missing_out


def test_render_treats_rich_markup_in_log_lines_literally() -> None:
    report = _sample_report(
        lines=[
            ExcerptLine(
                line_no=25, text="[bold red]literal[/bold red] [gw2] [ 90%]", highlight=True
            )
        ],
    )
    out = render_terminal(report, width=100)
    assert "[bold red]literal[/bold red] [gw2] [ 90%]" in out


def test_render_includes_ascii_safe_ai_summary() -> None:
    base = _sample_report()
    with_ai = base.model_copy(
        update={
            "ai": AiSummary(
                model="gpt-test",
                summary="Test failed \u2014 check [bold]assertion[/bold].",
                suggested_fix="Run pytest \u2714",
            )
        }
    )
    out = render_terminal(with_ai, width=100)
    assert out.isascii()
    out.encode("cp1252")
    assert "AI summary (gpt-test):" in out
    assert "Test failed ? check [bold]assertion[/bold]." in out
    assert "Suggested fix: Run pytest ?" in out
