"""Stage 5: GitHub-Flavored Markdown renderer for `Report`."""

from __future__ import annotations

import re
from typing import TextIO

from why_red.models.report import Report

_BACKTICK_RUN = re.compile(r"`+")


def _ascii_safe(value: str) -> str:
    """Replace non-ASCII code points with '?' so output always encodes on cp1252."""
    return value.encode("ascii", "replace").decode("ascii")


def _fence_for(content: str) -> str:
    """Return a backtick fence strictly longer than any backtick run in `content`."""
    runs = _BACKTICK_RUN.findall(content)
    longest = max((len(run) for run in runs), default=0)
    return "`" * max(3, longest + 1)


def _table_cell(value: str) -> str:
    """Escape a value for safe inclusion inside a single GFM table cell."""
    cleaned = _ascii_safe(value).replace("\r", " ").replace("\n", " ")
    return cleaned.replace("|", "\\|")


def _inline_code(value: str) -> str:
    """Wrap `value` in an inline Markdown code span safe against embedded backticks."""
    safe = _table_cell(value)
    runs = _BACKTICK_RUN.findall(safe)
    ticks = "`" * (max((len(run) for run in runs), default=0) + 1)
    if safe.startswith("`") or safe.endswith("`"):
        return f"{ticks} {safe} {ticks}"
    return f"{ticks}{safe}{ticks}"


def _format_excerpt_body(report: Report) -> str:
    """Format excerpt lines with right-aligned 1-based line numbers and gap markers."""
    excerpt = report.excerpt
    if not excerpt.lines:
        return ""
    num_width = max(4, len(str(excerpt.lines[-1].line_no)))
    out: list[str] = []
    prev_ln: int | None = None
    for entry in excerpt.lines:
        if prev_ln is not None and entry.line_no > prev_ln + 1:
            gap = entry.line_no - prev_ln - 1
            noun = "line" if gap == 1 else "lines"
            out.append(f"{' ' * num_width} ... ({gap} {noun} omitted)")
        marker = " > " if entry.highlight else " | "
        out.append(f"{entry.line_no:>{num_width}}{marker}{_ascii_safe(entry.text)}")
        prev_ln = entry.line_no
    return "\n".join(out)


def render_markdown(report: Report, *, file: TextIO | None = None) -> str:
    """Render `report` as pasteable, ASCII/cp1252-safe GitHub-Flavored Markdown."""
    run = report.run
    loc = report.location
    cls = report.classification
    excerpt = report.excerpt

    blocks: list[str] = []

    blocks.append(f"## {_ascii_safe(cls.failure_class.value)} (confidence {cls.confidence:.2f})")

    run_label = f"#{run.run_number} ({run.id})"
    run_ref = f"[{run_label}]({_table_cell(run.html_url)})" if run.html_url else run_label
    run_cell = f"{run_ref} {_inline_code(run.repo)} / {_inline_code(run.workflow_name)}"

    if loc is None:
        job_cell = "(none)"
        step_cell = "no failed job in this run"
    else:
        job_cell = f"{_inline_code(loc.job_name)} ({loc.job_id})"
        step_cell = f"{loc.step_number}. {_inline_code(loc.step_name)}"

    compression_cell = (
        f"{excerpt.total_lines} lines -> {len(excerpt.lines)} lines"
        f" ({excerpt.compression_ratio:.1f}x compression)"
    )

    table = "\n".join(
        [
            "| Run | Job | Step | Compression |",
            "| --- | --- | --- | --- |",
            f"| {run_cell} | {job_cell} | {step_cell} | {compression_cell} |",
        ]
    )
    blocks.append(table)

    if loc is not None:
        details = [f"Located: {_ascii_safe(loc.reason)}"]
        if loc.line_range is not None:
            details.append(f"log lines {loc.line_range[0]}-{loc.line_range[1]}")
        if loc.other_failed_steps:
            details.append(f"also failed: steps {loc.other_failed_steps}")
        blocks.append(" | ".join(details))

    body = _format_excerpt_body(report)
    if body:
        fence = _fence_for(body)
        blocks.append(f"{fence}text\n{body}\n{fence}")
    elif loc is not None:
        blocks.append("_(no log excerpt available)_")

    if cls.next_checks:
        next_lines = ["### Next steps", ""]
        for check in cls.next_checks:
            next_lines.append(f"- {_ascii_safe(check)}")
        blocks.append("\n".join(next_lines))

    if report.ai is not None:
        ai_lines = [
            f"### AI summary ({_inline_code(report.ai.model)})",
            "",
            _ascii_safe(report.ai.summary),
        ]
        if report.ai.suggested_fix:
            ai_lines.extend(["", f"**Suggested fix:** {_ascii_safe(report.ai.suggested_fix)}"])
        blocks.append("\n".join(ai_lines))

    rendered = "\n\n".join(blocks) + "\n"
    if file is not None:
        file.write(rendered)
    return rendered


__all__ = ["render_markdown"]
