from datetime import UTC, datetime

from flutter_qa.report.models import (
    AppSummary,
    Coverage,
    DeviceSummary,
    Finding,
    FindingKind,
    Report,
    Severity,
    Status,
    TestCase,
    Verdict,
)
from flutter_qa.report.render_md import render_markdown
from flutter_qa.util import redact


def make_report() -> Report:
    now = datetime(2026, 12, 27, 9, 0, 0, tzinfo=UTC)
    finding = Finding(
        id="QA-20261227-090000-fixture-001",
        kind=FindingKind.CONFIRMED_DEFECT,
        category="layout-overflow",
        severity=Severity.MEDIUM,
        confidence=0.95,
        screen="after tap 'open_overflow'",
        screenshot="screens/002.png",
        steps=["Install", "Launch", "tap 'open_overflow'"],
        expected="fits",
        actual="A RenderFlex overflowed by 40 pixels on the right.",
        logs=["I flutter : A RenderFlex overflowed by 40 pixels on the right.", "contact qa@example.com"],
        suggested_fix="use Expanded",
        source="logcat-scanner",
        evidence=["logs/logcat.txt line 12"],
    )
    crit = finding.model_copy(update={"id": "QA-20261227-090000-fixture-002", "severity": Severity.CRITICAL})
    return Report(
        tool_version="0.1.0",
        run_id="20261227-090000-fixture",
        run_dir="/tmp/run",
        app=AppSummary(name="fixture", package="dev.flutterqa.fixture", apk="/tmp/app.apk"),
        environment="local",
        device=DeviceSummary(
            id="emulator-5554",
            platform="android",
            name="qa_small",
            os_version="Android 16 (API 36)",
            width_px=720,
            height_px=1280,
            density=320,
            width_dp=360.0,
            state="device",
            self_booted=True,
        ),
        coverage=Coverage(
            cases_total=2, passed=1, failed=1, semantics_clickable=4, semantics_labeled=3, semantics_ratio=0.75
        ),
        cases=[
            TestCase(
                id="SMK-01",
                title="Device | ready",
                group="device",
                status=Status.PASSED,
                expected="e",
                actual="ok",
                evidence=["state=device"],
            ),
            TestCase(
                id="SMK-11",
                title="No overflow",
                group="scan",
                status=Status.FAILED,
                expected="e",
                actual="1 match\nsecond line",
                evidence=["QA-20261227-090000-fixture-001"],
            ),
        ],
        findings=[finding, crit],
        started_at=now,
        finished_at=now,
        verdict=Verdict.FAILED,
        artifacts=["report.json", "screens/001.png"],
        notes=["a note"],
        log_excerpt=["I flutter : A RenderFlex overflowed by 40 pixels on the right."],
    )


def test_render_sections() -> None:
    md = render_markdown(make_report())
    for section in (
        "## Summary",
        "## App / Environment / Device",
        "## Cases",
        "## Findings",
        "## Evidence",
        "## Log excerpt (redacted)",
    ):
        assert section in md
    assert "**FAILED**" in md
    assert "Device \\| ready" in md
    assert "1 match<br>second line" in md
    assert "360.0 dp wide" in md and "booted by flutter-qa" in md
    assert "3/4 clickable nodes labeled (75%)" in md
    assert md.index("fixture-002") < md.index("fixture-001")  # CRITICAL sorted first
    assert "1 CRITICAL" in md and "1 MEDIUM" in md


def test_render_redacts() -> None:
    redact.register("emulator-5554")
    md = render_markdown(make_report())
    assert "qa@example.com" not in md and "[REDACTED:email]" in md
    assert "emulator-5554" not in md


def test_render_empty() -> None:
    r = make_report().model_copy(
        update={"findings": [], "log_excerpt": [], "device": None, "notes": [], "artifacts": []}
    )
    md = render_markdown(r)
    assert "No findings." in md and "No log lines captured." in md and "**Device:** none" in md
