"""Typer entry point: fetch + cache + locate + classify + extract + render."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Annotated, Literal

import typer

from why_red import __version__
from why_red.fetch.cache import default_cache_dir
from why_red.fetch.github import GhError
from why_red.pipeline import Loaded, build_report, load_dir, load_run
from why_red.render.json import render_json
from why_red.render.markdown import render_markdown
from why_red.render.terminal import render_terminal

app = typer.Typer(add_completion=False, rich_markup_mode=None)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"why-red {__version__}")
        raise typer.Exit


def repo_from_git(cwd: Path | None = None) -> str | None:
    """`owner/name` from the origin remote, or None when not in a GitHub checkout."""
    try:
        proc = subprocess.run(
            ["git", "remote", "get-url", "origin"], capture_output=True, text=True, cwd=cwd
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    url = proc.stdout.strip().removesuffix(".git")
    for prefix in ("https://github.com/", "git@github.com:", "ssh://git@github.com/"):
        if url.startswith(prefix):
            return url.removeprefix(prefix)
    return None


@app.command()
def main(
    run_id: Annotated[int | None, typer.Argument(help="GitHub Actions run id.")] = None,
    repo: Annotated[
        str | None, typer.Option("--repo", "-R", help="owner/name; default: origin remote.")
    ] = None,
    fixture: Annotated[
        Path | None, typer.Option(help="Read a fixture/cache directory instead of GitHub.")
    ] = None,
    cache_dir: Annotated[Path | None, typer.Option(help="Override the cache directory.")] = None,
    no_cache: Annotated[bool, typer.Option("--no-cache", help="Bypass the cache.")] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit the report as JSON (schema/report.schema.json)."),
    ] = False,
    markdown_output: Annotated[
        bool, typer.Option("--markdown", help="Emit the report as GitHub-Flavored Markdown.")
    ] = False,
    ai: Annotated[
        bool,
        typer.Option(
            "--ai/--no-ai",
            help="Add an optional AI summary on top of the deterministic report.",
        ),
    ] = False,
    version: Annotated[
        bool, typer.Option("--version", "-V", callback=_version, is_eager=True)
    ] = False,
) -> None:
    """Explain why a GitHub Actions run failed."""
    if json_output and markdown_output:
        typer.echo("error: --json and --markdown are mutually exclusive", err=True)
        raise typer.Exit(2)
    output_format: Literal["terminal", "json", "markdown"] = (
        "json" if json_output else ("markdown" if markdown_output else "terminal")
    )
    if fixture is not None:
        loaded = load_dir(fixture)
    else:
        if run_id is None:
            typer.echo("error: a run id is required (or --fixture DIR)", err=True)
            raise typer.Exit(2)
        repo = repo or repo_from_git()
        if repo is None:
            typer.echo("error: --repo owner/name required (no GitHub origin remote)", err=True)
            raise typer.Exit(2)
        root = None if no_cache else (cache_dir or default_cache_dir())
        try:
            loaded = load_run(repo, run_id, root)
        except GhError as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(1) from exc
    _print_report(loaded, output_format=output_format, ai=ai)


def _print_report(
    loaded: Loaded,
    *,
    output_format: Literal["terminal", "json", "markdown"] = "terminal",
    ai: bool = False,
) -> None:
    report = build_report(loaded, ai=ai)
    if output_format == "json":
        render_json(report, file=sys.stdout)
    elif output_format == "markdown":
        render_markdown(report, file=sys.stdout)
    else:
        render_terminal(report, file=sys.stdout)
    for err in loaded.log_errors.values():
        typer.echo(f"warning: {err}", err=True)
