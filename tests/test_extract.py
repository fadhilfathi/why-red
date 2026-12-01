"""Stage 4 extraction tests: line-number fidelity across all fixtures, noise
stripping, stack-frame collapsing, UNCLASSIFIED fallbacks, and latency."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from why_red.extract import clean_line, extract, is_noise_line
from why_red.models.failure import Classification, Evidence, FailureClass
from why_red.models.run import Location
from why_red.pipeline import build_report, classify_in, load_dir, locate_in
from why_red.render.terminal import render_terminal

CASES = Path(__file__).resolve().parents[1] / "fixtures" / "cases"
SLUGS = sorted(p.name for p in CASES.iterdir() if p.is_dir())


def _loc(job_id: int = 1, line_range: tuple[int, int] | None = None) -> Location:
    return Location(
        job_id=job_id,
        job_name="test",
        step_number=1,
        step_name="run tests",
        reason="only failed step in job",
        line_range=line_range,
    )


def _unclassified() -> Classification:
    return Classification(failure_class=FailureClass.UNCLASSIFIED, confidence=0.0)


@pytest.mark.parametrize("slug", SLUGS)
def test_excerpt_line_numbers_match_raw_fixture_lines(slug: str) -> None:
    """Every excerpt line must map to its exact 1-based line in the raw fixture log."""
    loaded = load_dir(CASES / slug)
    loc = locate_in(loaded)
    assert loc is not None
    raw_log = loaded.logs[loc.job_id]
    raw_lines = raw_log.split("\n")

    cls = classify_in(loaded, loc)
    excerpt = extract(raw_log, cls, loc)

    assert excerpt.job_id == loc.job_id
    assert excerpt.total_lines == len(raw_lines)
    assert excerpt.lines, f"{slug}: expected non-empty excerpt"
    assert excerpt.compression_ratio > 1.0

    for entry in excerpt.lines:
        assert 1 <= entry.line_no <= len(raw_lines)
        expected = clean_line(raw_lines[entry.line_no - 1])
        assert entry.text == expected, f"{slug} L{entry.line_no}: mismatch against raw fixture"

    by_line = {entry.line_no: entry for entry in excerpt.lines}
    for ev in cls.evidence:
        assert ev.line_no in by_line, f"{slug}: evidence L{ev.line_no} missing from excerpt"
        assert by_line[ev.line_no].highlight is True


def test_clean_line_strips_ansi_timestamps_and_crlf() -> None:
    raw = "2026-09-16T10:00:00.1234567Z \x1b[31mFAILED\x1b[0m tests/test_a.py::test_b\r"
    assert clean_line(raw) == "FAILED tests/test_a.py::test_b"

    # Private-mode CSI and OSC hyperlink sequences are also stripped.
    osc = "\x1b[?25l\x1b]8;;https://example.com\x07link\x1b]8;;\x07\x1b[?25h"
    assert clean_line(osc) == "link"


def test_noise_stripping_drops_progress_bars_cr_groups_chatter_and_blanks() -> None:
    noise_samples = [
        "2026-09-16T10:00:00.0000000Z ##[group]Run pytest",
        "2026-09-16T10:00:00.0000000Z ##[endgroup]",
        "2026-09-16T10:00:00.0000000Z    ",
        "0% [>     ]\r50% [===>  ]\r100% [======]",
        "2026-09-16T10:00:00.0000000Z [=========>    ] 65%",
        "2026-09-16T10:00:00.0000000Z  42%|####      | 42/100",
        "2026-09-16T10:00:00.0000000Z Downloading requests-2.32.0.whl (64 kB)",
        "2026-09-16T10:00:00.0000000Z Collecting pytest>=8.2",
        "2026-09-16T10:00:00.0000000Z Resolved 37 packages in 120ms",
    ]
    for raw in noise_samples:
        assert is_noise_line(raw, clean_line(raw)), f"expected noise: {raw!r}"

    # Normal Windows CRLF lines and real error lines must NOT be dropped.
    kept_samples = [
        "2026-09-16T10:00:00.0000000Z FAILED tests/test_a.py::test_b\r",
        "2026-09-16T10:00:00.0000000Z AssertionError: expected 1 == 2\r",
        "2026-09-16T10:00:00.0000000Z ##[error]Process completed with exit code 1.",
    ]
    for raw in kept_samples:
        assert not is_noise_line(raw, clean_line(raw)), f"should keep: {raw!r}"


def test_extract_preserves_original_line_numbers_across_dropped_noise() -> None:
    log = "\n".join(
        [
            "2026-09-16T10:00:00.0000000Z ##[group]Run pytest",  # L1 noise
            "2026-09-16T10:00:00.0000000Z Collecting pytest",  # L2 noise
            "2026-09-16T10:00:00.0000000Z step context before",  # L3 keep
            "progress 10%\rprogress 50%\rprogress 100%",  # L4 noise (embedded CR)
            "2026-09-16T10:00:01.0000000Z \x1b[31mFAILED\x1b[0m a::b - boom",  # L5 evidence
            "2026-09-16T10:00:01.0000000Z ",  # L6 blank noise
            "2026-09-16T10:00:01.0000000Z [======>   ] 70%",  # L7 progress noise
            "2026-09-16T10:00:01.0000000Z AssertionError: bad",  # L8 keep
            "2026-09-16T10:00:01.0000000Z ##[endgroup]",  # L9 noise
        ]
    )
    cls = Classification(
        failure_class=FailureClass.TEST_FAILURE,
        confidence=0.9,
        rule_id="pytest.failed_line",
        evidence=[Evidence(line_no=5, text="2026-09-16T10:00:01.0000000Z FAILED a::b - boom")],
    )
    excerpt = extract(log, cls, _loc())
    assert excerpt.total_lines == 9
    assert [(e.line_no, e.text, e.highlight) for e in excerpt.lines] == [
        (3, "step context before", False),
        (5, "FAILED a::b - boom", True),
        (8, "AssertionError: bad", False),
    ]
    assert excerpt.compression_ratio == pytest.approx(9 / 3)


def test_evidence_line_with_embedded_cr_is_kept_and_cleaned() -> None:
    log = "setup\nold\rFAILED a::b - boom\nafter"
    cls = Classification(
        failure_class=FailureClass.TEST_FAILURE,
        confidence=0.9,
        rule_id="pytest.failed_line",
        evidence=[Evidence(line_no=2, text="FAILED a::b - boom")],
    )
    excerpt = extract(log, cls, _loc())
    by_line = {e.line_no: e for e in excerpt.lines}
    assert 2 in by_line
    assert by_line[2].text == "FAILED a::b - boom"
    assert by_line[2].highlight is True


def test_consecutive_stack_frames_collapse_to_first_occurrence() -> None:
    log = "\n".join(
        [
            "Caused by: java.io.IOException: Connection reset by peer",  # L1 evidence
            "\tat org.example.Foo.a(Foo.java:10)",  # L2 first frame (kept)
            "\tat org.example.Foo.b(Foo.java:20)",  # L3 collapsed
            "\tat org.example.Foo.c(Foo.java:30)",  # L4 collapsed
            "Done.",  # L5 kept
        ]
    )
    cls = Classification(
        failure_class=FailureClass.NETWORK_FAILURE,
        confidence=0.75,
        rule_id="network.reset_or_unreachable",
        evidence=[
            Evidence(line_no=1, text="Caused by: java.io.IOException: Connection reset by peer")
        ],
    )
    excerpt = extract(log, cls, _loc())
    assert [e.line_no for e in excerpt.lines] == [1, 2, 5]


def test_unclassified_anchors_on_last_generic_error_in_step_region() -> None:
    lines = [f"line {i}" for i in range(1, 31)]
    lines[4] = "early error outside step"  # L5
    lines[19] = "fatal: something broke"  # L20 (inside step 10..25)
    lines[28] = "later error outside step"  # L29
    excerpt = extract(
        "\n".join(lines), _unclassified(), _loc(line_range=(10, 25)), before=2, after=2
    )
    assert [e.line_no for e in excerpt.lines] == [18, 19, 20, 21, 22]
    assert all(not e.highlight for e in excerpt.lines)


def test_unclassified_without_error_pattern_falls_back_to_last_20_lines() -> None:
    lines = [f"normal output {i}" for i in range(1, 41)]
    excerpt = extract("\n".join(lines), _unclassified(), _loc(line_range=(1, 40)))
    assert [e.line_no for e in excerpt.lines] == list(range(21, 41))


def test_empty_log_returns_empty_excerpt() -> None:
    excerpt = extract("", _unclassified(), _loc(job_id=7))
    assert excerpt.job_id == 7
    assert excerpt.total_lines == 0
    assert excerpt.lines == []
    assert excerpt.compression_ratio == 0.0


def test_largest_fixture_completes_under_five_seconds() -> None:
    """End-to-end load -> locate -> classify -> extract -> render on the largest
    committed fixture must finish well under the 5 s P4 budget."""
    largest_dir = max(
        (CASES / slug for slug in SLUGS),
        key=lambda d: sum(p.stat().st_size for p in d.glob("*.log")),
    )
    t0 = time.perf_counter()
    loaded = load_dir(largest_dir)
    report = build_report(loaded)
    rendered = render_terminal(report)
    elapsed = time.perf_counter() - t0

    assert rendered
    assert report.excerpt.lines
    assert elapsed < 5.0, f"largest fixture ({largest_dir.name}) took {elapsed:.2f}s (limit 5.0s)"
