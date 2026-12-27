from pathlib import Path

from flutter_qa.engines.scanners import RULES, confidence, finding_kind, scan_log, strip_prefix
from flutter_qa.report.models import FindingKind

PKG = "dev.flutterqa.fixture"


def read(fixtures: Path, name: str) -> str:
    return (fixtures / "logcat" / name).read_text(encoding="utf-8")


def test_clean_run_has_no_matches(fixtures: Path) -> None:
    found = scan_log(read(fixtures, "clean_run.txt"), PKG)
    assert all(not v for v in found.values())


def test_crash_run_real_logcat(fixtures: Path) -> None:
    found = scan_log(read(fixtures, "crash_run.txt"), PKG)
    assert len(found["crash"]) == 1  # main + crash buffer copies are deduplicated
    m = found["crash"][0]
    assert m.confirmed and "Process: dev.flutterqa.fixture" in m.message
    assert any("planted crash from the platform channel" in c for c in m.context)
    assert finding_kind(m) == FindingKind.CONFIRMED_DEFECT and confidence(m) == 0.98
    assert not found["overflow"] and not found["flutter_error"]


def test_overflow_run_real_logcat(fixtures: Path) -> None:
    found = scan_log(read(fixtures, "overflow_run.txt"), PKG)
    assert [m.message for m in found["overflow"]] == ["A RenderFlex overflowed by 40 pixels on the right."]
    assert not found["flutter_error"], "the EXCEPTION CAUGHT BY header of an overflow is not double-counted"
    assert not found["crash"]


def test_anr_and_other_flutter_errors() -> None:
    text = "\n".join(
        [
            "12-27 10:00:00.000   681   700 E ActivityManager: ANR in dev.flutterqa.fixture (dev.flutterqa.fixture/.Main)",
            "12-27 10:00:00.000   681   700 E ActivityManager: ANR in dev.flutterqa.fixture.other",
            "12-27 10:00:01.000  1234  1234 I flutter : ══╡ EXCEPTION CAUGHT BY WIDGETS LIBRARY ╞═══",
            "12-27 10:00:01.000  1234  1234 I flutter : The following StateError was thrown building Home:",
            "12-27 10:00:02.000  1234  1234 I flutter : Another exception was thrown: Bad state: no element",
            "12-27 10:00:03.000  1234  1234 I flutter : Another exception was thrown: A RenderFlex overflowed by 9 pixels",
            "12-27 10:00:04.000  999  999 E AndroidRuntime: FATAL EXCEPTION: main",
            "12-27 10:00:04.000  999  999 E AndroidRuntime: Process: com.other.app, PID: 999",
        ]
    )
    found = scan_log(text, PKG)
    assert len(found["anr"]) == 1
    assert [m.message.split(":")[0] for m in found["flutter_error"]] == [
        "══╡ EXCEPTION CAUGHT BY WIDGETS LIBRARY ╞═══ The following StateError was thrown building Home",
        "Another exception was thrown",
    ]
    assert found["overflow"][0].message == "A RenderFlex overflowed by 9 pixels"
    crash = found["crash"][0]
    assert not crash.confirmed and finding_kind(crash) == FindingKind.SUSPECTED_DEFECT and confidence(crash) == 0.6


def test_strip_prefix_and_rules() -> None:
    assert strip_prefix("12-27 11:58:47.221  7839  7839 I flutter : hello") == "hello"
    assert strip_prefix("plain") == "plain"
    assert [r.case_id for r in RULES] == ["SMK-09", "SMK-10", "SMK-11", "SMK-12", "SMK-13"]
    assert [r.severity.value for r in RULES] == ["CRITICAL", "HIGH", "MEDIUM", "HIGH", "HIGH"]
    assert RULES[-1].category == "dart-unhandled-exception" and RULES[-1].needle == "Unhandled Exception"


SEEDED = "Unhandled Exception: Bad state: seeded unhandled exception"


def test_unhandled_exception_real_logcat(fixtures: Path) -> None:
    text = read(fixtures, "unhandled_run.txt")
    assert "/Users/" not in text, "personal paths must be redacted from fixtures"
    found = scan_log(text, PKG)
    assert [m.message for m in found["unhandled_exception"]] == [SEEDED]
    m = found["unhandled_exception"][0]
    assert "dart_vm_initializer.cc" in m.line
    frames = [strip_prefix(c) for c in m.context[1:]]
    assert (
        frames
        and frames[0].startswith("#0")
        and all(f.startswith("#") or f == "<asynchronous suspension>" for f in frames)
    )
    assert any("_seededUnhandled" in f for f in frames)
    assert finding_kind(m) == FindingKind.CONFIRMED_DEFECT and confidence(m) == 0.95
    assert not found["crash"] and not found["flutter_error"] and not found["overflow"]


def test_no_unhandled_false_positive_on_other_logs(fixtures: Path) -> None:
    for name in ("clean_run.txt", "crash_run.txt", "overflow_run.txt"):
        assert not scan_log(read(fixtures, name), PKG)["unhandled_exception"], name


def test_unhandled_and_framework_report_of_same_event_is_one_finding(fixtures: Path) -> None:
    framework = [
        "12-27 13:40:00.000  4321  4321 I flutter : ══╡ EXCEPTION CAUGHT BY GESTURE ╞═══",
        "12-27 13:40:00.000  4321  4321 I flutter : The following StateError was thrown while handling a gesture:",
        "12-27 13:40:00.000  4321  4321 I flutter : Bad state: seeded unhandled exception",
    ]
    other = "12-27 13:40:01.000  4321  4321 I flutter : Another exception was thrown: Bad state: something else"
    text = "\n".join([*framework, read(fixtures, "unhandled_run.txt"), other])
    found = scan_log(text, PKG)
    assert [m.message for m in found["unhandled_exception"]] == [SEEDED]
    assert [m.message for m in found["flutter_error"]] == ["Another exception was thrown: Bad state: something else"]


def test_unhandled_without_stack_keeps_only_the_line() -> None:
    line = "12-27 13:40:00.000  4321  4321 E flutter : [ERROR:flutter/runtime/dart_vm_initializer.cc(40)] Unhandled Exception: oops"
    found = scan_log(line + "\n12-27 13:40:00.100  4321  4321 I flutter : unrelated", PKG)
    m = found["unhandled_exception"][0]
    assert m.message == "Unhandled Exception: oops" and m.context == [line]
