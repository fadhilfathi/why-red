"""Stage 6: optional AI summary over deterministic classification and excerpt."""

from __future__ import annotations

import http.client
import json
import os
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from why_red import __version__
from why_red.models.excerpt import Excerpt
from why_red.models.failure import Classification
from why_red.models.report import AiSummary
from why_red.redact import redact

_DEFAULT_TIMEOUT_SECONDS = 15.0
_SYSTEM_PROMPT = (
    "You explain GitHub Actions CI failures concisely from a deterministic "
    'classification and a minimal log excerpt. Reply with JSON {"summary": '
    '"1-2 sentence explanation", "suggested_fix": "concrete next action or null"}.'
)


def _build_endpoint(base_url: str) -> str | None:
    """Validate an HTTPS base URL and resolve its OpenAI chat completions endpoint."""
    cleaned = base_url.strip().rstrip("/")
    if not cleaned:
        return None
    parts = urllib.parse.urlsplit(cleaned)
    if parts.scheme.lower() != "https" or not parts.netloc:
        return None
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def _format_redacted_excerpt(excerpt: Excerpt) -> str:
    """Render `excerpt` lines and scrub secrets before sending to any external API."""
    if not excerpt.lines:
        return "(no log excerpt available)"
    raw = "\n".join(f"{line.line_no}: {line.text}" for line in excerpt.lines)
    return redact(raw)


def build_prompt(classification: Classification, excerpt: Excerpt) -> str:
    """Build the bounded, redacted user prompt from `classification` and `excerpt` only."""
    parts = [
        f"Failure class: {classification.failure_class.value}",
        f"Confidence: {classification.confidence:.2f}",
    ]
    if classification.rule_id:
        parts.append(f"Rule: {classification.rule_id}")
    if classification.next_checks:
        parts.append("Next checks: " + "; ".join(classification.next_checks))
    parts.append("")
    parts.append("Excerpt:")
    parts.append(_format_redacted_excerpt(excerpt))
    return redact("\n".join(parts))


def _strip_code_fence(text: str) -> str:
    """Remove an outer markdown code fence when a model wraps JSON in ```...```."""
    stripped = text.strip()
    if not (stripped.startswith("```") and stripped.endswith("```")):
        return stripped
    lines = stripped.splitlines()
    if len(lines) < 3:
        return stripped
    return "\n".join(lines[1:-1]).strip()


def _parse_content(content: str, model_name: str) -> AiSummary | None:
    """Parse model output (JSON object or plain prose) into `AiSummary`."""
    cleaned = content.strip()
    if not cleaned:
        return None
    candidate = _strip_code_fence(cleaned)
    if candidate.startswith(("{", "[")):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            parsed = None
        else:
            if isinstance(parsed, dict):
                summary_raw = parsed.get("summary")
                if not isinstance(summary_raw, str) or not summary_raw.strip():
                    return None
                fix_raw = parsed.get("suggested_fix")
                suggested_fix = (
                    fix_raw.strip() if isinstance(fix_raw, str) and fix_raw.strip() else None
                )
                return AiSummary(
                    model=model_name,
                    summary=summary_raw.strip(),
                    suggested_fix=suggested_fix,
                )
            return None
    return AiSummary(model=model_name, summary=cleaned, suggested_fix=None)


def _parse_response(payload: Any, fallback_model: str) -> AiSummary | None:
    """Parse an OpenAI-compatible `/chat/completions` JSON response."""
    if not isinstance(payload, dict):
        return None
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    if not isinstance(first, dict):
        return None
    message = first.get("message")
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if not isinstance(content, str):
        return None
    resp_model = payload.get("model")
    model_name = (
        resp_model.strip() if isinstance(resp_model, str) and resp_model.strip() else fallback_model
    )
    return _parse_content(content, model_name)


def summarize(
    classification: Classification,
    excerpt: Excerpt,
    *,
    environ: Mapping[str, str] | None = None,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
) -> AiSummary | None:
    """Request an optional `AiSummary` via an OpenAI-compatible HTTPS endpoint.

    Reads `WHY_RED_AI_BASE_URL`, `WHY_RED_AI_API_KEY`, and `WHY_RED_AI_MODEL`.
    Sends only `classification` and the redacted `excerpt` (never the full log).
    Returns `None` on missing config, non-HTTPS URLs, HTTP/network errors,
    timeouts, or malformed payloads.
    """
    env = os.environ if environ is None else environ
    base_url = env.get("WHY_RED_AI_BASE_URL", "")
    api_key = env.get("WHY_RED_AI_API_KEY", "").strip()
    model = env.get("WHY_RED_AI_MODEL", "").strip()
    endpoint = _build_endpoint(base_url)
    if endpoint is None or not api_key or not model:
        return None

    request_body = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(classification, excerpt)},
        ],
    }
    data = json.dumps(request_body).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"why-red/{__version__}",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = getattr(resp, "geturl", lambda: endpoint)()
            if (
                isinstance(final_url, str)
                and final_url
                and urllib.parse.urlsplit(final_url).scheme.lower() != "https"
            ):
                return None
            raw = resp.read()
        if not isinstance(raw, (bytes, bytearray)):
            return None
        parsed = json.loads(bytes(raw).decode("utf-8"))
        return _parse_response(parsed, model)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        UnicodeError,
        http.client.HTTPException,
        ValidationError,
    ):
        return None


__all__ = ["build_prompt", "summarize"]
