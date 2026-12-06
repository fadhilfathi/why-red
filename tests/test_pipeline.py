"""pipeline.classify_in's own branches: it must be honest about UNCLASSIFIED
before it ever touches a rule, for the two cases where there is nothing to
read (locate found nothing; the log for the located job never arrived)."""

from __future__ import annotations

from why_red.models.failure import Classification, FailureClass
from why_red.models.report import AiSummary
from why_red.models.run import Conclusion, Job, Location, Run, Step
from why_red.pipeline import Loaded, build_report, classify_in, extract_in


def _run() -> Run:
    return Run(id=1, repo="o/r", workflow_name="CI", run_number=1, event="push", head_sha="0" * 40)


def test_no_location_is_unclassified_without_touching_any_rule() -> None:
    loaded = Loaded(run=_run(), logs={1: "FAILED a::b - x\n"})
    result = classify_in(loaded, None)
    assert result.failure_class is FailureClass.UNCLASSIFIED
    assert result.confidence == 0.0
    assert result.evidence == []


def test_location_without_a_fetched_log_is_unclassified() -> None:
    loaded = Loaded(run=_run(), logs={})  # log for job 1 never arrived (see log_errors)
    loc = Location(job_id=1, job_name="j", step_number=1, step_name="s", reason="r")
    result = classify_in(loaded, loc)
    assert result.failure_class is FailureClass.UNCLASSIFIED
    assert result.confidence == 0.0


def test_location_with_a_fetched_log_runs_the_real_engine() -> None:
    loaded = Loaded(run=_run(), logs={1: "FAILED a::b - x\n"})
    loc = Location(job_id=1, job_name="j", step_number=1, step_name="s", reason="r")
    result = classify_in(loaded, loc)
    assert result.failure_class is FailureClass.TEST_FAILURE


def test_extract_in_handles_no_location_and_missing_log() -> None:
    uncls = Classification(failure_class=FailureClass.UNCLASSIFIED, confidence=0.0)
    loaded = Loaded(run=_run(), logs={})
    assert extract_in(loaded, None, uncls).lines == []
    loc = Location(job_id=1, job_name="j", step_number=1, step_name="s", reason="r")
    empty = extract_in(loaded, loc, uncls)
    assert empty.job_id == 1
    assert empty.lines == []


def test_build_report_wires_locate_classify_and_extract() -> None:
    run = Run(
        id=1,
        repo="o/r",
        workflow_name="CI",
        run_number=1,
        event="push",
        head_sha="0" * 40,
        conclusion=Conclusion.FAILURE,
        jobs=[
            Job(
                id=10,
                name="test",
                conclusion=Conclusion.FAILURE,
                steps=[Step(number=1, name="pytest", conclusion=Conclusion.FAILURE)],
            )
        ],
    )
    loaded = Loaded(run=run, logs={10: "setup\nFAILED tests/test_a.py::test_b - boom\ndone\n"})
    report = build_report(loaded)
    assert report.location is not None
    assert report.location.job_id == 10
    assert report.classification.failure_class is FailureClass.TEST_FAILURE
    assert any(line.line_no == 2 and line.highlight for line in report.excerpt.lines)
    assert report.ai is None


def test_build_report_wires_optional_ai_only_when_enabled(monkeypatch: object) -> None:
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    run = Run(
        id=1,
        repo="o/r",
        workflow_name="CI",
        run_number=1,
        event="push",
        head_sha="0" * 40,
        conclusion=Conclusion.FAILURE,
        jobs=[
            Job(
                id=10,
                name="test",
                conclusion=Conclusion.FAILURE,
                steps=[Step(number=1, name="pytest", conclusion=Conclusion.FAILURE)],
            )
        ],
    )
    loaded = Loaded(run=run, logs={10: "FAILED tests/test_a.py::test_b - boom\n"})

    monkeypatch.setattr(
        "why_red.pipeline.summarize",
        lambda cls, exc: AiSummary(model="gpt-test", summary="boom", suggested_fix="fix it"),
    )
    off = build_report(loaded)
    assert off.ai is None

    on = build_report(loaded, ai=True)
    assert on.ai is not None
    assert on.ai.summary == "boom"
    assert on.ai.suggested_fix == "fix it"
