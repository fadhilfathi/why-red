"""Stage 5 JSON renderer and JSON Schema contract tests."""

from __future__ import annotations

import io
import json
from pathlib import Path

import jsonschema
import pytest

from why_red.models.report import Report
from why_red.pipeline import build_report, load_dir
from why_red.render.json import format_report_schema, render_json, report_json_schema

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schema" / "report.schema.json"
CASES = ROOT / "fixtures" / "cases"
SLUGS = sorted(p.name for p in CASES.iterdir() if p.is_dir())


def test_committed_schema_is_valid_draft_2020_12() -> None:
    assert SCHEMA_PATH.is_file(), "schema/report.schema.json is missing; run `make schema`"
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)


def test_committed_schema_matches_report_model_without_drift() -> None:
    """Fail if `Report` changes without regenerating `schema/report.schema.json`."""
    committed_text = SCHEMA_PATH.read_text(encoding="utf-8")
    expected_text = format_report_schema()
    assert committed_text == expected_text, (
        "schema/report.schema.json drifted from Report model; run `make schema`"
    )
    assert json.loads(committed_text) == report_json_schema()


@pytest.mark.parametrize("slug", SLUGS)
def test_fixture_json_validates_against_committed_schema(slug: str) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    report = build_report(load_dir(CASES / slug))
    raw_bytes = io.BytesIO()
    cp1252_stream = io.TextIOWrapper(raw_bytes, encoding="cp1252", errors="strict", newline="\n")
    rendered = render_json(report, file=cp1252_stream)
    cp1252_stream.flush()

    decoded = raw_bytes.getvalue().decode("cp1252")
    assert decoded == rendered
    assert rendered.isascii(), f"{slug}: non-ASCII leaked into JSON output"

    payload = json.loads(rendered)
    validator.validate(payload)
    assert Report.model_validate(payload) == report
