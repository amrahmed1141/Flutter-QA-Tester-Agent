"""Logcat scanners: crashes, ANRs, RenderFlex overflows and Flutter framework errors."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from flutter_qa.report.models import FindingKind, Severity

_PREFIX_RE = re.compile(r"^\d\d-\d\d \d\d:\d\d:\d\d\.\d+\s+\d+\s+\d+\s+[VDIWEFA]\s+[^:]*?:\s?")


@dataclass(frozen=True)
class ScanRule:
    id: str
    case_id: str
    title: str
    needle: str
    severity: Severity
    category: str
    expected: str
    suggested_fix: str


RULES: tuple[ScanRule, ...] = (
    ScanRule(
        "crash",
        "SMK-09",
        "No fatal exception (FATAL EXCEPTION)",
        "FATAL EXCEPTION",
        Severity.CRITICAL,
        "crash",
        "The app runs without an uncaught exception (no 'FATAL EXCEPTION' in logcat).",
        "Read the stack trace below; catch the exception or fix its cause (native/platform-channel code).",
    ),
    ScanRule(
        "anr",
        "SMK-10",
        "No ANR (Application Not Responding)",
        "ANR in <package>",
        Severity.HIGH,
        "anr",
        "The main thread stays responsive (no 'ANR in <package>').",
        "Move blocking work off the main/UI thread (isolates, async I/O, background threads).",
    ),
    ScanRule(
        "overflow",
        "SMK-11",
        "No RenderFlex overflow",
        "A RenderFlex overflowed",
        Severity.MEDIUM,
        "layout-overflow",
        "Layouts fit the screen (no 'A RenderFlex overflowed' on this device size).",
        "Make the Row/Column flexible: wrap children in Expanded/Flexible, allow wrapping (Wrap) or scrolling,"
        " or size from LayoutBuilder constraints instead of fixed widths.",
    ),
    ScanRule(
        "flutter_error",
        "SMK-12",
        "No Flutter framework exception (EXCEPTION CAUGHT BY)",
        "EXCEPTION CAUGHT BY",
        Severity.HIGH,
        "flutter-error",
        "No exception reported by the Flutter framework.",
        "Fix the exception reported by the framework (see the error and the widget that caused it).",
    ),
)
RULES_BY_ID = {r.id: r for r in RULES}


@dataclass
class LogMatch:
    rule_id: str
    line_no: int  # 1-based line in the scanned text
    line: str
    message: str
    context: list[str] = field(default_factory=list)
    confirmed: bool = True


def strip_prefix(line: str) -> str:
    return _PREFIX_RE.sub("", line).strip()


def _context(lines: list[str], start: int, count: int) -> list[str]:
    out: list[str] = []
    for ln in lines[start : start + count]:
        if ln.startswith("### ") and out:
            break
        out.append(ln)
    return out


def scan_log(text: str, package: str) -> dict[str, list[LogMatch]]:
    """Return rule id -> matches (deduplicated by message)."""
    lines = text.splitlines()
    found: dict[str, list[LogMatch]] = {r.id: [] for r in RULES}
    seen: set[tuple[str, str]] = set()
    anr_re = re.compile(rf"ANR in {re.escape(package)}(?![\w.])")

    def add(rule: str, i: int, message: str, ctx: list[str], confirmed: bool = True) -> None:
        key = (rule, message)
        if key in seen:
            return
        seen.add(key)
        found[rule].append(LogMatch(rule, i + 1, lines[i], message, ctx, confirmed))

    for i, line in enumerate(lines):
        if "FATAL EXCEPTION" in line:
            ctx = _context(lines, i, 30)
            nxt = strip_prefix(lines[i + 1]) if i + 1 < len(lines) else ""
            mine = any(f"Process: {package}," in c or f"Process: {package} " in c for c in ctx[:4])
            add("crash", i, f"{strip_prefix(line)} | {nxt}", ctx, confirmed=mine)
        elif anr_re.search(line):
            add("anr", i, strip_prefix(line), _context(lines, i, 15))
        elif "A RenderFlex overflowed" in line:
            msg = strip_prefix(line).removeprefix("Another exception was thrown: ")
            add("overflow", i, msg, _context(lines, i, 12))
        elif "EXCEPTION CAUGHT BY" in line:
            window = lines[i + 1 : i + 6]
            if any("RenderFlex overflowed" in w for w in window[:2]):
                continue  # reported by the overflow rule
            ctx = _context(lines, i, 15)
            detail = next((strip_prefix(w) for w in window if strip_prefix(w)), "")
            add("flutter_error", i, f"{strip_prefix(line)} {detail}".strip(), ctx)
        elif "Another exception was thrown:" in line:
            add("flutter_error", i, strip_prefix(line), _context(lines, i, 3))
    return found


def finding_kind(match: LogMatch) -> FindingKind:
    return FindingKind.CONFIRMED_DEFECT if match.confirmed else FindingKind.SUSPECTED_DEFECT


def confidence(match: LogMatch) -> float:
    if not match.confirmed:
        return 0.6
    return {"crash": 0.98, "anr": 0.95, "overflow": 0.95, "flutter_error": 0.9}[match.rule_id]
