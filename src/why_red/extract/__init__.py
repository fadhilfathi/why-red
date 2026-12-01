"""Stage 4: extract the smallest log excerpt that explains the failure.

Every `ExcerptLine` keeps its original 1-based line number from the raw job log.
ANSI escape sequences and leading GitHub Actions timestamps are stripped for
display; progress bars, group markers, dependency-download chatter, and blank
lines are dropped as noise (evidence lines are never dropped).
"""

from __future__ import annotations

import re

from why_red.models.excerpt import Excerpt, ExcerptLine
from why_red.models.failure import Classification
from why_red.models.run import Location
from why_red.text import strip_ansi, strip_timestamp

_GROUP_MARKER_RE = re.compile(r"^##\[(?:group|endgroup)\]")
_PROGRESS_BAR_RE = re.compile(
    r"\[[=#\-*>.\s]*[=#>]{2,}[=#\-*>.\s]*\]"
    r"|\b\d{1,3}%\s*\|.*\|"
)
_DOWNLOAD_CHATTER_RE = re.compile(
    r"^(?:Downloading|Collecting|Resolved \d+ packages?|Using cached"
    r"|Preparing metadata|Installing collected packages|Fetching|Unpacking)\b"
)
_GENERIC_ERROR_RE = re.compile(r"error|Error|ERROR|FAIL|fatal|panic|Traceback|exit code")

# Stack-frame patterns normalized for collapsing consecutive duplicate frames.
_STACK_FRAME_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("java_at", re.compile(r"^\s*at\s+[\w.$/<>-]+\([^)]*\)\s*$")),
    ("py_file", re.compile(r'^\s*File\s+"[^"]+",\s+line\s+\d+')),
    ("js_at", re.compile(r"^\s*at\s+.+:\d+:\d+\)?\s*$")),
    ("go_file", re.compile(r"^\s*\S+\.go:\d+(?:\s+\+0x[0-9a-fA-F]+)?\s*$")),
)

_UNCLASSIFIED_FALLBACK_LINES = 20


def clean_line(raw: str) -> str:
    """Clean one raw log line for display without changing its line number.

    Strips trailing CR (Windows CRLF), resolves any embedded CR overwrites to
    the last non-empty segment, strips ANSI escapes, and strips the leading
    GitHub Actions timestamp.
    """
    line = raw.rstrip("\r")
    if "\r" in line:
        segments = [seg for seg in line.split("\r") if seg]
        line = segments[-1] if segments else ""
    return strip_timestamp(strip_ansi(line))


def is_noise_line(raw: str, cleaned: str) -> bool:
    """Return True when a raw/cleaned log line is progress or boilerplate noise."""
    if "\r" in raw.rstrip("\r"):
        return True
    stripped = cleaned.strip()
    if not stripped:
        return True
    if _GROUP_MARKER_RE.match(stripped):
        return True
    if _PROGRESS_BAR_RE.search(stripped):
        return True
    return bool(_DOWNLOAD_CHATTER_RE.match(stripped))


def _stack_frame_kind(cleaned: str) -> str | None:
    for kind, pattern in _STACK_FRAME_PATTERNS:
        if pattern.match(cleaned):
            return kind
    return None


def _merge_windows(windows: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not windows:
        return []
    ordered = sorted(windows)
    merged: list[tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _select_indices(
    raw_lines: list[str],
    cleaned_lines: list[str],
    evidence_nos: set[int],
    location: Location | None,
    before: int,
    after: int,
) -> list[int]:
    total = len(raw_lines)
    if total == 0:
        return []

    if evidence_nos:
        windows = _merge_windows(
            [(max(1, ln - before), min(total, ln + after)) for ln in evidence_nos]
        )
        kept: list[int] = []
        for start, end in windows:
            for ln in range(start, end + 1):
                if ln in evidence_nos or not is_noise_line(
                    raw_lines[ln - 1], cleaned_lines[ln - 1]
                ):
                    kept.append(ln)
        return kept

    # UNCLASSIFIED: search inside the located step's line range when known.
    if location is not None and location.line_range is not None:
        region_start = max(1, min(location.line_range[0], total))
        region_end = max(region_start, min(location.line_range[1], total))
    else:
        region_start, region_end = 1, total

    anchor: int | None = None
    for ln in range(region_end, region_start - 1, -1):
        if is_noise_line(raw_lines[ln - 1], cleaned_lines[ln - 1]):
            continue
        if _GENERIC_ERROR_RE.search(cleaned_lines[ln - 1]):
            anchor = ln
            break

    if anchor is not None:
        win_start = max(region_start, anchor - before)
        win_end = min(region_end, anchor + after)
        return [
            ln
            for ln in range(win_start, win_end + 1)
            if not is_noise_line(raw_lines[ln - 1], cleaned_lines[ln - 1])
        ]

    # No generic error line matched: keep up to the last 20 non-noise lines of the region.
    non_noise = [
        ln
        for ln in range(region_start, region_end + 1)
        if not is_noise_line(raw_lines[ln - 1], cleaned_lines[ln - 1])
    ]
    return non_noise[-_UNCLASSIFIED_FALLBACK_LINES:]


def extract(
    log_text: str,
    classification: Classification,
    location: Location | None = None,
    *,
    before: int = 3,
    after: int = 8,
) -> Excerpt:
    """Build a minimal `Excerpt` around the located failure.

    Every `ExcerptLine` carries its original 1-based line number in `log_text`.
    Consecutive kept lines matching the same stack-frame pattern collapse to
    the first occurrence (the renderer shows the gap as an omitted-lines marker).
    """
    job_id = location.job_id if location is not None else 0
    if not log_text:
        return Excerpt(job_id=job_id, total_lines=0)

    raw_lines = log_text.split("\n")
    total_lines = len(raw_lines)
    cleaned_lines = [clean_line(raw) for raw in raw_lines]
    evidence_nos = {ev.line_no for ev in classification.evidence if 1 <= ev.line_no <= total_lines}

    selected = _select_indices(raw_lines, cleaned_lines, evidence_nos, location, before, after)

    excerpt_lines: list[ExcerptLine] = []
    prev_frame_kind: str | None = None
    prev_ln: int | None = None
    for ln in selected:
        cleaned = cleaned_lines[ln - 1]
        is_evidence = ln in evidence_nos
        frame_kind = _stack_frame_kind(cleaned)
        if (
            not is_evidence
            and frame_kind is not None
            and frame_kind == prev_frame_kind
            and prev_ln is not None
            and ln == prev_ln + 1
        ):
            prev_ln = ln
            continue
        excerpt_lines.append(ExcerptLine(line_no=ln, text=cleaned, highlight=is_evidence))
        prev_frame_kind = frame_kind
        prev_ln = ln

    return Excerpt(job_id=job_id, total_lines=total_lines, lines=excerpt_lines)


__all__ = ["clean_line", "extract", "is_noise_line"]
