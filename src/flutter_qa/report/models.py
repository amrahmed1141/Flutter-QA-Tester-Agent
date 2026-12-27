"""Pydantic models for test cases, findings and the run report."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from pydantic import BaseModel, Field, model_validator


class Status(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    BLOCKED = "blocked"
    NOT_EXECUTED = "not_executed"
    ERROR = "error"


class Severity(StrEnum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


SEVERITY_ORDER = [Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO]


class FindingKind(StrEnum):
    CONFIRMED_DEFECT = "CONFIRMED_DEFECT"
    SUSPECTED_DEFECT = "SUSPECTED_DEFECT"
    UX_RECOMMENDATION = "UX_RECOMMENDATION"


class Verdict(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    BLOCKED = "blocked"
    ERROR = "error"
    INCOMPLETE = "incomplete"


class TestCase(BaseModel):
    __test__: ClassVar[bool] = False  # not a pytest test class

    id: str
    title: str
    group: str
    status: Status
    expected: str
    actual: str = ""
    evidence: list[str] = Field(default_factory=list)
    reason: str | None = None

    @model_validator(mode="after")
    def _evidence_rules(self) -> TestCase:
        if self.status == Status.PASSED and not [e for e in self.evidence if e.strip()]:
            raise ValueError(f"case {self.id} is PASSED but has no evidence")
        if self.status in (Status.BLOCKED, Status.NOT_EXECUTED) and not self.reason:
            raise ValueError(f"case {self.id} is {self.status.value} but has no reason")
        return self


class Finding(BaseModel):
    id: str = Field(pattern=r"^QA-[A-Za-z0-9._-]+-\d{3}$")
    kind: FindingKind
    category: str
    severity: Severity
    confidence: float = Field(ge=0.0, le=1.0)
    screen: str | None = None
    screenshot: str | None = None
    steps: list[str] = Field(default_factory=list)
    expected: str
    actual: str
    logs: list[str] = Field(default_factory=list)
    suggested_fix: str | None = None
    source: str
    evidence: list[str] = Field(min_length=1)


class AppSummary(BaseModel):
    name: str
    package: str
    apk: str | None = None


class DeviceSummary(BaseModel):
    id: str
    platform: str
    name: str
    os_version: str
    width_px: int | None = None
    height_px: int | None = None
    density: int | None = None
    width_dp: float | None = None
    state: str
    self_booted: bool = False


class Coverage(BaseModel):
    cases_total: int = 0
    passed: int = 0
    failed: int = 0
    blocked: int = 0
    not_executed: int = 0
    error: int = 0
    semantics_clickable: int | None = None
    semantics_labeled: int | None = None
    semantics_ratio: float | None = None


class Report(BaseModel):
    schema_version: int = 1
    tool_version: str
    run_id: str
    run_dir: str
    app: AppSummary
    environment: str
    device: DeviceSummary | None
    coverage: Coverage
    cases: list[TestCase]
    findings: list[Finding]
    started_at: datetime
    finished_at: datetime
    verdict: Verdict
    artifacts: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    log_excerpt: list[str] = Field(default_factory=list)


def count_cases(cases: list[TestCase]) -> Coverage:
    cov = Coverage(cases_total=len(cases))
    for c in cases:
        setattr(cov, c.status.value, getattr(cov, c.status.value) + 1)
    return cov


def compute_verdict(cases: list[TestCase]) -> Verdict:
    statuses = {c.status for c in cases}
    if not cases or statuses == {Status.BLOCKED}:
        return Verdict.BLOCKED
    if Status.FAILED in statuses:
        return Verdict.FAILED
    if Status.ERROR in statuses:
        return Verdict.ERROR
    if statuses & {Status.BLOCKED, Status.NOT_EXECUTED}:
        return Verdict.INCOMPLETE
    return Verdict.PASSED


EXIT_CODES: dict[Verdict, int] = {
    Verdict.PASSED: 0,
    Verdict.FAILED: 1,
    Verdict.BLOCKED: 2,
    Verdict.ERROR: 3,
    Verdict.INCOMPLETE: 3,
}
