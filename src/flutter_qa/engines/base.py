"""Engine protocol and result type."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from flutter_qa.devices.hierarchy import SemanticsCoverage
from flutter_qa.report.models import Finding, Status, TestCase
from flutter_qa.run.context import RunContext

__all__ = ["Engine", "EngineResult", "Status"]


@dataclass
class EngineResult:
    engine: str
    cases: list[TestCase] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    semantics: SemanticsCoverage | None = None
    log_excerpt: list[str] = field(default_factory=list)


class Engine(Protocol):
    name: str

    def available(self, ctx: RunContext) -> tuple[bool, str]: ...

    def run(self, ctx: RunContext) -> EngineResult: ...
