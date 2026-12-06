"""Offline structural and security checks for the root composite `action.yml`."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ACTION_PATH = Path(__file__).resolve().parents[1] / "action.yml"
SHA_PIN = re.compile(r"@[0-9a-f]{40}$")
EXPR_PATTERN = re.compile(r"\$\{\{")


def _load_action() -> dict[str, Any]:
    raw = ACTION_PATH.read_text(encoding="utf-8")
    assert raw.isascii(), "action.yml must be ASCII-safe"
    data = yaml.safe_load(raw)
    assert isinstance(data, dict)
    return data


def test_action_metadata_and_inputs() -> None:
    action = _load_action()
    assert action["name"] == "why-red"
    assert isinstance(action["description"], str)
    assert action["description"]

    inputs = action["inputs"]
    assert isinstance(inputs, dict)
    for key in ("run-id", "format", "github-token", "ai"):
        assert key in inputs, f"missing required input {key!r}"
        assert isinstance(inputs[key].get("description"), str)
        assert inputs[key]["description"]

    assert inputs["format"]["default"] == "markdown"
    assert inputs["ai"]["default"] == "false"


def test_action_composite_steps_are_pinned_and_injection_safe() -> None:
    action = _load_action()
    runs = action["runs"]
    assert runs["using"] == "composite"
    steps = runs["steps"]
    assert isinstance(steps, list)
    assert steps

    uses_count = 0
    writes_summary = False
    for step in steps:
        if "uses" in step:
            uses_count += 1
            ref = str(step["uses"]).strip()
            assert SHA_PIN.search(ref), f"action {ref!r} is not pinned to a 40-char commit SHA"
        if "run" in step:
            assert step.get("shell"), f"composite run step {step.get('name')!r} must set shell"
            script = str(step["run"])
            assert not EXPR_PATTERN.search(script), (
                f"step {step.get('name')!r} interpolates ${{{{ ... }}}} directly in run:; "
                "pass values via env: instead"
            )
            if "GITHUB_STEP_SUMMARY" in script:
                writes_summary = True

    assert uses_count >= 1
    assert writes_summary, "action.yml must write markdown output to $GITHUB_STEP_SUMMARY"


def test_action_installs_from_action_checkout() -> None:
    action = _load_action()
    steps = action["runs"]["steps"]
    install_steps = [step for step in steps if step.get("name") == "Install why-red"]
    assert len(install_steps) == 1, "expected exactly one 'Install why-red' step"

    step = install_steps[0]
    env = step.get("env")
    assert isinstance(env, dict), "Install why-red step must pass ACTION_PATH via env:"
    assert env.get("ACTION_PATH") == "${{ github.action_path }}"

    script = str(step.get("run", ""))
    assert 'uv tool install "$ACTION_PATH"' in script
    assert not re.search(r"\b(?:uv\s+tool|pip)\s+install\b.*\bwhy-red\b", script), (
        "action.yml must install from the action checkout, not from a package index"
    )


def test_action_passes_ai_env_vars_safely() -> None:
    action = _load_action()
    steps = action["runs"]["steps"]
    run_step = next(step for step in steps if step.get("name") == "Run why-red")
    env = run_step.get("env")
    assert isinstance(env, dict)
    assert env.get("WHY_RED_AI") == "${{ inputs.ai }}"
    assert env.get("WHY_RED_AI_BASE_URL") == "${{ env.WHY_RED_AI_BASE_URL }}"
    assert env.get("WHY_RED_AI_API_KEY") == "${{ env.WHY_RED_AI_API_KEY }}"
    assert env.get("WHY_RED_AI_MODEL") == "${{ env.WHY_RED_AI_MODEL }}"
