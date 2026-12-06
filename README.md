# why-red

Tells you why a GitHub Actions run failed: failure class, the log lines that prove it, and what to check next.

[![CI](https://img.shields.io/github/actions/workflow/status/fadhilfathi/why-red/ci.yml?branch=main)](https://github.com/fadhilfathi/why-red/actions)
[![Release](https://img.shields.io/github/v/release/fadhilfathi/why-red)](https://github.com/fadhilfathi/why-red/releases)
[![License](https://img.shields.io/github/license/fadhilfathi/why-red)](LICENSE)

## Before / After

**Before:** `fixtures/cases/pytest-test-failure-matrix` — a real failed `pytest-dev/pytest` GitHub Actions job log (`build (windows-py315)`): **974 raw lines** of timestamps, environment setup, wheel installs, and test progress output.

**After:** `why-red --fixture fixtures/cases/pytest-test-failure-matrix` (**11 lines**, **88.5x compression**):

```text
+- TEST_FAILURE (confidence 0.90) ---------------------------------------------+
| run 34964800998 pytest-dev/pytest 'test' completed/failure                   |
| url https://github.com/pytest-dev/pytest/actions/runs/34964800998            |
| job  104401099719 build (windows-py315)                                      |
| step 6 Test without coverage                                                 |
| why  only failed step in job                                                 |
| log lines 619-945                                                            |
|                                                                              |
|  925 | -------------- generated xml file: D:\a\pytest\pytest\junit.xml       |
| ---------------                                                              |
|  926 | =========================== short test summary info                   |
| ===========================                                                  |
|  927 > FAILED testing/test_skipping.py::test_skipped_folding - Failed:       |
| nomatch: '*SKIP*2*test_one.py: Folding'                                      |
|  928 |     and: '============================= test session starts           |
| ============================='                                               |
|  929 |     and: 'platform win32 -- Python 3.15.0rc2,                         |
| pytest-9.2.0.dev322+g38b51f34c, pluggy-1.6.0'                                |
|  930 |     and: 'rootdir:                                                    |
| C:\\Users\\runneradmin\\AppData\\Local\\Temp\\pytest-of-unknown\\pytest-0\\t |
| est_skipped_folding0'                                                        |
|  931 |     and: 'collected 2 items'                                          |
|  932 |     and: ''                                                           |
|  933 |     and: 'test_one.py ss                                              |
| [100%]'                                                                      |
|  934 |     and: ''                                                           |
|  935 |     and: '=========================== short test summary info         |
| ==========================='                                                 |
|                                                                              |
| Next steps:                                                                  |
|   - Re-run the named test in isolation: pytest <path>::<test>.               |
|   - Check whether the assertion or fixture it depends on changed recently.   |
+- 974 lines -> 11 lines (88.5x compression) ----------------------------------+
```

## Quickstart

```bash
uv tool install git+https://github.com/fadhilfathi/why-red@v1.1.0
# or: pipx install git+https://github.com/fadhilfathi/why-red@v1.1.0
```

You can also download and install the wheel (`.whl`) directly from the [GitHub Release assets](https://github.com/fadhilfathi/why-red/releases/latest). PyPI distribution is planned (see [docs/RELEASING.md](docs/RELEASING.md)).

Requires the `gh` CLI, authenticated (`gh auth status`).

```bash
why-red <run-id>               # ASCII/cp1252-safe Rich terminal panel
why-red <run-id> --json        # JSON matching schema/report.schema.json
why-red <run-id> --markdown    # GitHub-Flavored Markdown (pasteable into issues/PRs)
why-red <run-id> --ai          # Optional AI summary on top of deterministic output
```

`--json`, `--markdown`, and the default terminal output are mutually exclusive.

Read-only: never comments, reruns, or cancels.

### Output formats

- **Terminal (default):** Rich panel using ASCII box-drawing characters (safe under Windows `cp1252`), with 1-based log line numbers, `>` evidence markers, omitted-line counts, compression ratio, and next steps.
- **`--json`:** Serializes the Pydantic `Report` model (`schema_version: 1`) as ASCII-safe JSON validated against the committed JSON Schema in [schema/report.schema.json](schema/report.schema.json) (regenerate with `make schema`).
- **`--markdown`:** Emits GitHub-Flavored Markdown with a failure-class heading, a summary table (run link, job, step, compression), a safely fenced excerpt block (fence length automatically exceeds any backtick run in the log), and a next-steps checklist.

### GitHub Action

Run `why-red` directly in a workflow to diagnose a failed run and append the Markdown report to `$GITHUB_STEP_SUMMARY`:

```yaml
- name: Diagnose failed workflow run
  if: failure()
  uses: fadhilfathi/why-red@v1.1.0
  with:
    run-id: ${{ github.run_id }}      # numeric run ID or full Actions run URL
    format: markdown                  # markdown (default), json, or terminal
    github-token: ${{ github.token }} # needs actions: read
    ai: "false"                       # optional ("true" enables --ai when WHY_RED_AI_* are set)
```

See [action.yml](action.yml) for the composite action definition.

## Measured numbers

All numbers below are measured directly against the 12 committed fixtures in `fixtures/cases/`:

- **Compression across 12 fixtures:** 22,979 raw lines -> 131 excerpt lines (**175.4x** aggregate; per-fixture range **13.6x – 1,600.0x**, median **206.5x**).
- **Runtime on the largest fixture (`spring-boot-network-failure-2`, 4,459 lines):** **47.4 ms** median (49.7 ms max over 5 runs, end-to-end load + locate + classify + extract + render).
- **Classification accuracy (`docs/ACCURACY.md`):** **1.00 precision / 1.00 recall** on the 3 shipped classes (`LINT_FAILURE`, `NETWORK_FAILURE`, `TEST_FAILURE`, support = 2 each) and **6/6** outside-class control fixtures correctly returned as `UNCLASSIFIED` (single-labeler caveat below).

## What it does

1. Fetch — pulls the run, its jobs, and logs via `gh api`.
2. Locate — finds the failing job and step.
3. Classify — deterministically assigns one failure class.
4. Extract — pulls the smallest log excerpt that explains the failure, with real line numbers.
5. Render — prints to terminal, or emits `--json` / `--markdown`.
6. Optional AI — `--ai` adds prose on top of the deterministic result.

## Failure classes

3 of 15 classes ship a rule as of this writing. "Ships" means the class has
at least 2 real, hand-labeled fixtures in the committed corpus (the minimum
to avoid tuning a rule to a single example — see `docs/LABELING.md`). A
class below that bar is still recognised here, but `why-red` reports
`UNCLASSIFIED` for it rather than guess: a tool that classifies three things
correctly beats one that guesses at fifteen, and an honest "I don't know"
beats a confidently wrong diagnosis. Growing the corpus to cover more
classes is ongoing work, not a release gate.

| Class | Meaning | Ships in P3? |
|---|---|---|
| DEPENDENCY_RESOLUTION | Package manager could not resolve or install dependencies. | not yet (1 fixture) |
| COMPILATION_ERROR | Source failed to compile or build. | not yet (1 fixture) |
| TEST_FAILURE | A test assertion failed. | yes |
| FLAKY_TEST | Test failed but shows signs of non-determinism (retry/pass pattern). | not yet (0 fixtures — needs direct in-log retry evidence, which is rare in public logs) |
| OOM_KILLED | Process was killed for exceeding memory limits. | not yet (0 fixtures — GitHub-hosted runners have generous default memory) |
| TIMEOUT | A step or job exceeded its time limit. | not yet (1 fixture) |
| DISK_FULL | Runner ran out of disk space. | not yet (0 fixtures — hosted runners have generous default disk) |
| AUTH_FAILURE | Authentication or authorization to a service failed. | not yet (0 fixtures — every public candidate found so far was a false positive on the class signature, not a real failure caused by rejected credentials) |
| RATE_LIMITED | A request was rejected for exceeding a rate limit. | not yet (0 fixtures — same reason as AUTH_FAILURE) |
| NETWORK_FAILURE | A network request failed (DNS, connection reset, unreachable). | yes |
| CACHE_MISS | A required cache was missing or invalid. | not yet (0 fixtures — cache misses are common in logs but a later failure clearly *caused by* one is not) |
| LINT_FAILURE | A linter or formatter check failed. | yes (both fixtures are the same eslint rule set two days apart — weaker diversity than the other two shipped classes; see `docs/LABELING.md`) |
| MISSING_SECRET | A required secret or environment variable was absent. | not yet (1 fixture — this one fails loudly when it happens; it is finding a second public example, not the class itself, that is slow) |
| CONFIG_ERROR | Workflow or tool configuration was invalid. | not yet (1 fixture) |
| INFRASTRUCTURE | Failure originated in GitHub's infrastructure, not the job itself. | not yet (1 fixture) |
| UNCLASSIFIED | An honest answer: no rule matched. Shown with the best candidate excerpt. | always the fallback |

## Accuracy

Per-class precision, recall, and the UNCLASSIFIED rate are measured against
the committed fixture corpus and reported, with the exact numbers, in
`docs/ACCURACY.md` (regenerate with `make measure`). Corpus status: 12 real,
redacted, hand-labeled fixtures; per-class counts and sourcing notes in
`docs/LABELING.md`.

Labels were assigned by a single labeler (the maintainer, against criteria
committed before any label was assigned) — there is no independent second
labeler, and `docs/ACCURACY.md` says so plainly rather than implying a
consensus ground truth that does not exist. If you think a specific fixture
in the corpus is mislabeled, or `why-red` got a run of yours wrong, the
[misclassification issue template](https://github.com/fadhilfathi/why-red/issues/new?template=misclassification.yml)
is exactly for that — external disagreement is the only independent check a
solo project has, and it is wanted.

## Optional AI layer

`--ai` adds a concise summary and suggested fix on top of the deterministic classification (explicitly disabled by `--no-ai`, off by default). Bring your own key via an OpenAI-compatible HTTPS base URL:

- `WHY_RED_AI_BASE_URL` (`https://` required; non-HTTPS URLs are rejected)
- `WHY_RED_AI_API_KEY`
- `WHY_RED_AI_MODEL`

Uses Python's stdlib `urllib.request` with zero extra runtime dependencies. Only the deterministic classification and redacted excerpt are sent, never the full log. Missing configuration, HTTP/network errors, timeouts, or malformed responses degrade cleanly to `ai = null` without affecting deterministic output. Never required -- the tool is fully functional without it.

## Limitations

- GitHub Actions only.
- Requires `gh` CLI authentication.
- Subject to GitHub's log retention limits (logs are deleted after 90 days by default).
- Classification is rule-based; reports UNCLASSIFIED when unsure.

## Development

```bash
uv sync --all-groups
make gate
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/ROADMAP.md](docs/ROADMAP.md), [docs/RELEASING.md](docs/RELEASING.md), and [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache-2.0. See [LICENSE](LICENSE).
