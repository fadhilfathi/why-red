# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-01

### Added

- **Project scaffolding & schemas (P0):** Package layout (`why-red`), strict Pydantic v2 models (`run`, `classification`, `excerpt`, `report`), CI gate across Python 3.11–3.13 and Windows, and security checks (gitleaks full-history scan and SHA-pinned GitHub Actions enforcement).
- **Fetch, cache & locate pipeline (P1):** Read-only `gh api` client with explicit handling for in-progress (`200` XML), expired (`410`), and missing (`404`) logs; filesystem cache keyed by run ID and `updated_at` (`--cache-dir`, `--no-cache`); failing job/step locator handling continue-on-error, cleanup-masked failures, matrix legs, and timeouts; fixture harvest script (`fixtures/harvest.py`) with token, email, and IP redaction.
- **Fixture corpus & labeling criteria (P2):** Pre-committed labeling criteria and overlap tie-break rules (`docs/LABELING.md`) backed by 12 real, redacted, hand-labeled GitHub Actions failure fixtures across multiple languages and toolchains.
- **Deterministic classification engine (P3):** Rule-based classifier shipping rules for `TEST_FAILURE`, `LINT_FAILURE`, and `NETWORK_FAILURE` (each backed by at least 2 real fixtures) with evidence line numbers, honest `UNCLASSIFIED` fallback for unsupported classes, and corpus accuracy measurement (`fixtures/measure.py`, `docs/ACCURACY.md`).
- **Log excerpt extraction & terminal renderer (P4):** Minimal excerpt extractor stripping ANSI escape codes, timestamps, and progress-bar noise, collapsing stack frames, preserving 1-based log line numbers, and reporting compression ratios; ASCII/cp1252-safe Rich terminal panel output.
- **Machine-readable outputs & GitHub Action (P5):** `--json` output validated against the committed Draft 2020-12 JSON Schema (`schema/report.schema.json`), pasteable `--markdown` GitHub-Flavored Markdown output with safe dynamic code fences, and a composite GitHub Action (`action.yml`) that appends diagnosis reports to `$GITHUB_STEP_SUMMARY`.
- **Release & repository hardening (P5):** Branch protection on `main` requiring PRs and all CI/security checks (`gate (3.11)`, `gate (3.12)`, `gate (3.13)`, `windows-smoke`, `gitleaks`, `pinned-actions`). Initial distribution is via GitHub Releases and `git+https://` install, with PyPI Trusted Publishing planned (see `docs/RELEASING.md`).

[1.0.0]: https://github.com/fadhilfathi/why-red/releases/tag/v1.0.0
