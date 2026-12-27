from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from flutter_qa.report.models import (
    EXIT_CODES,
    AppSummary,
    Coverage,
    Finding,
    FindingKind,
    Report,
    Severity,
    Status,
    TestCase,
    Verdict,
    compute_verdict,
    count_cases,
)


def case(status: Status, cid: str = "C1") -> TestCase:
    reason = "r" if status in (Status.BLOCKED, Status.NOT_EXECUTED) else None
    return TestCase(id=cid, title="t", group="g", status=status, expected="e", evidence=["ev"], reason=reason)


def test_passed_without_evidence_raises() -> None:
    with pytest.raises(ValidationError, match="PASSED but has no evidence"):
        TestCase(id="C1", title="t", group="g", status=Status.PASSED, expected="e")
    with pytest.raises(ValidationError, match="no evidence"):
        TestCase(id="C1", title="t", group="g", status=Status.PASSED, expected="e", evidence=["  "])


def test_failed_without_evidence_is_allowed() -> None:
    assert TestCase(id="C1", title="t", group="g", status=Status.FAILED, expected="e").status == Status.FAILED


def test_blocked_needs_reason() -> None:
    with pytest.raises(ValidationError, match="no reason"):
        TestCase(id="C1", title="t", group="g", status=Status.BLOCKED, expected="e")


def test_finding_validation() -> None:
    f = Finding(
        id="QA-20261227-101010-fixture-001",
        kind=FindingKind.CONFIRMED_DEFECT,
        category="crash",
        severity=Severity.CRITICAL,
        confidence=0.9,
        expected="x",
        actual="y",
        source="logcat-scanner",
        evidence=["logs/logcat.txt line 3"],
    )
    assert f.severity == Severity.CRITICAL
    with pytest.raises(ValidationError):
        Finding(**{**f.model_dump(), "id": "BAD-1"})
    with pytest.raises(ValidationError):
        Finding(**{**f.model_dump(), "confidence": 1.5})
    with pytest.raises(ValidationError):
        Finding(**{**f.model_dump(), "evidence": []})


@pytest.mark.parametrize(
    ("statuses", "verdict"),
    [
        ([Status.PASSED, Status.PASSED], Verdict.PASSED),
        ([Status.PASSED, Status.FAILED, Status.ERROR], Verdict.FAILED),
        ([Status.PASSED, Status.ERROR], Verdict.ERROR),
        ([Status.BLOCKED, Status.BLOCKED], Verdict.BLOCKED),
        ([Status.PASSED, Status.NOT_EXECUTED], Verdict.INCOMPLETE),
        ([], Verdict.BLOCKED),
    ],
)
def test_verdict(statuses: list[Status], verdict: Verdict) -> None:
    assert compute_verdict([case(s, f"C{i}") for i, s in enumerate(statuses)]) == verdict


def test_exit_codes_and_counts() -> None:
    assert EXIT_CODES[Verdict.PASSED] == 0 and EXIT_CODES[Verdict.FAILED] == 1 and EXIT_CODES[Verdict.BLOCKED] == 2
    cov = count_cases([case(Status.PASSED), case(Status.FAILED), case(Status.BLOCKED), case(Status.BLOCKED)])
    assert (cov.cases_total, cov.passed, cov.failed, cov.blocked) == (4, 1, 1, 2)


def test_report_roundtrip() -> None:
    now = datetime.now(UTC)
    r = Report(
        tool_version="0.1.0",
        run_id="20261227-101010-fixture",
        run_dir="/tmp/x",
        app=AppSummary(name="fixture", package="dev.flutterqa.fixture"),
        environment="local",
        device=None,
        coverage=Coverage(),
        cases=[case(Status.PASSED)],
        findings=[],
        started_at=now,
        finished_at=now,
        verdict=Verdict.PASSED,
    )
    again = Report.model_validate_json(r.model_dump_json())
    assert again.cases[0].evidence == ["ev"]
