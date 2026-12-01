"""Stage 5: render a `Report` for humans (terminal, markdown) or machines (JSON)."""

from __future__ import annotations

from why_red.render.json import (
    SCHEMA_URI,
    format_report_schema,
    render_json,
    report_json_schema,
    write_report_schema,
)
from why_red.render.markdown import render_markdown
from why_red.render.terminal import build_panel, render_terminal

__all__ = [
    "SCHEMA_URI",
    "build_panel",
    "format_report_schema",
    "render_json",
    "render_markdown",
    "render_terminal",
    "report_json_schema",
    "write_report_schema",
]
