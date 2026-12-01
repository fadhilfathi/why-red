"""Generate `schema/report.schema.json` from the Pydantic `Report` model."""

from __future__ import annotations

import sys
from pathlib import Path

from why_red.render.json import write_report_schema

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "schema" / "report.schema.json"


def main() -> int:
    write_report_schema(DEFAULT_OUTPUT)
    sys.stdout.write(f"wrote {DEFAULT_OUTPUT}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
