"""Stage 5: JSON renderer and JSON Schema generator for `Report`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TextIO

from why_red.models.report import Report

SCHEMA_URI = "https://json-schema.org/draft/2020-12/schema"


def report_json_schema() -> dict[str, Any]:
    """Return the Draft 2020-12 JSON Schema for serialized `Report` payloads."""
    schema = Report.model_json_schema(mode="serialization")
    return {"$schema": SCHEMA_URI, **schema}


def format_report_schema() -> str:
    """Return the canonical formatted JSON Schema string (ASCII-safe)."""
    return json.dumps(report_json_schema(), indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def write_report_schema(path: Path) -> None:
    """Write the canonical JSON Schema for `Report` to `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(format_report_schema(), encoding="utf-8", newline="\n")


def render_json(report: Report, *, file: TextIO | None = None) -> str:
    """Serialize `report` as indented, ASCII/cp1252-safe JSON."""
    payload = json.loads(report.model_dump_json())
    rendered = json.dumps(payload, indent=2, ensure_ascii=True) + "\n"
    if file is not None:
        file.write(rendered)
    return rendered


__all__ = [
    "SCHEMA_URI",
    "format_report_schema",
    "render_json",
    "report_json_schema",
    "write_report_schema",
]
