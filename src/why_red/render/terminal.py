"""Stage 5: ASCII / cp1252-safe Rich terminal renderer for `Report`."""

from __future__ import annotations

import io
from typing import TextIO

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.text import Text

from why_red.models.failure import FailureClass
from why_red.models.report import Report


def _ascii_safe(value: str) -> str:
    """Replace any non-ASCII code point with '?' so output always encodes on cp1252."""
    return value.encode("ascii", "replace").decode("ascii")


def _border_style(failure_class: FailureClass) -> str:
    if failure_class is FailureClass.UNCLASSIFIED:
        return "yellow"
    return "red"


def build_panel(report: Report) -> Panel:
    """Construct the Rich `Panel` for `report` using strictly ASCII box drawing."""
    run = report.run
    loc = report.location
    cls = report.classification
    excerpt = report.excerpt

    lines: list[Text] = []

    run_line = f"run {run.id} {run.repo} {run.workflow_name!r} {run.status}/{run.conclusion.value}"
    lines.append(Text(_ascii_safe(run_line), style="bold"))
    if run.html_url:
        lines.append(Text(_ascii_safe(f"url {run.html_url}"), style="dim"))

    if loc is None:
        lines.append(Text("no failed job in this run", style="green"))
    else:
        lines.append(Text(_ascii_safe(f"job  {loc.job_id} {loc.job_name}")))
        lines.append(Text(_ascii_safe(f"step {loc.step_number} {loc.step_name}")))
        lines.append(Text(_ascii_safe(f"why  {loc.reason}"), style="dim"))
        if loc.other_failed_steps:
            lines.append(Text(_ascii_safe(f"also failed: steps {loc.other_failed_steps}")))
        if loc.line_range is not None:
            lines.append(Text(f"log lines {loc.line_range[0]}-{loc.line_range[1]}", style="dim"))

    if excerpt.lines:
        lines.append(Text(""))
        num_width = max(4, len(str(excerpt.lines[-1].line_no)))
        prev_ln: int | None = None
        for entry in excerpt.lines:
            if prev_ln is not None and entry.line_no > prev_ln + 1:
                gap = entry.line_no - prev_ln - 1
                noun = "line" if gap == 1 else "lines"
                lines.append(Text(f"{' ' * num_width} ... ({gap} {noun} omitted)", style="dim"))
            row = Text()
            row.append(f"{entry.line_no:>{num_width}}", style="dim")
            if entry.highlight:
                row.append(" > ", style="bold red")
                row.append(_ascii_safe(entry.text), style="bold red")
            else:
                row.append(" | ", style="dim")
                row.append(_ascii_safe(entry.text))
            lines.append(row)
            prev_ln = entry.line_no
    elif loc is not None:
        lines.append(Text(""))
        lines.append(Text("(no log excerpt available)", style="dim"))

    if cls.next_checks:
        lines.append(Text(""))
        lines.append(Text("Next steps:", style="bold"))
        for check in cls.next_checks:
            lines.append(Text(_ascii_safe(f"  - {check}")))

    if report.ai is not None:
        lines.append(Text(""))
        lines.append(Text(_ascii_safe(f"AI summary ({report.ai.model}):"), style="bold"))
        for sline in report.ai.summary.splitlines() or [report.ai.summary]:
            lines.append(Text(_ascii_safe(f"  {sline}")))
        if report.ai.suggested_fix:
            fix_lines = report.ai.suggested_fix.splitlines() or [report.ai.suggested_fix]
            lines.append(Text(_ascii_safe(f"  Suggested fix: {fix_lines[0]}")))
            for fline in fix_lines[1:]:
                lines.append(Text(_ascii_safe(f"    {fline}")))

    title = Text(
        _ascii_safe(f"{cls.failure_class.value} (confidence {cls.confidence:.2f})"),
        style="bold",
    )
    subtitle = Text(
        f"{excerpt.total_lines} lines -> {len(excerpt.lines)} lines"
        f" ({excerpt.compression_ratio:.1f}x compression)",
        style="dim",
    )
    return Panel(
        Group(*lines),
        title=title,
        title_align="left",
        subtitle=subtitle,
        subtitle_align="left",
        box=box.ASCII,
        border_style=_border_style(cls.failure_class),
    )


def render_terminal(
    report: Report,
    *,
    file: TextIO | None = None,
    width: int | None = None,
    no_color: bool = False,
) -> str:
    """Render `report` as an ASCII / cp1252-safe Rich panel.

    When `file` is provided, writes directly to `file` and returns the rendered
    text. Colors are enabled only when `file` is an interactive TTY and
    `no_color` is False.
    """
    panel = build_panel(report)
    is_tty = bool(file is not None and not no_color and getattr(file, "isatty", lambda: False)())
    buf = io.StringIO()
    console = Console(
        file=buf,
        width=width or (None if is_tty else 80),
        no_color=not is_tty,
        force_terminal=is_tty,
        safe_box=True,
        legacy_windows=False,
        highlight=False,
    )
    console.print(panel)
    rendered = _ascii_safe(buf.getvalue())
    if file is not None:
        file.write(rendered)
    return rendered


__all__ = ["build_panel", "render_terminal"]
