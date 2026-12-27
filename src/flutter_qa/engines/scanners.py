"""Logcat scanners: crashes, ANRs, RenderFlex overflows, Flutter framework errors and unhandled Dart exceptions."""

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
    ScanRule(
        "unhandled_exception",
        "SMK-13",
        "No unhandled Dart exception (Unhandled Exception)",
        "Unhandled Exception",
        Severity.HIGH,
        "dart-unhandled-exception",
        "No uncaught Dart error reaches the engine (no 'Unhandled Exception' in logcat).",
        "Await the Future or handle its error (try/catch, catchError, PlatformDispatcher.onError) in the async"
        " code shown in the stack trace below.",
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


def _stack_context(lines: list[str], start: int, limit: int = 30, preamble: int = 5) -> list[str]:
    """The matched line plus the Dart stack that follows it (#0 ... and <asynchronous suspension> lines).

    Up to `preamble` non-stack lines before the first frame are kept (multi-line error messages).
    """
    out = [lines[start]]
    in_stack = False
    extra = 0
    for ln in lines[start + 1 : start + limit]:
        body = strip_prefix(ln)
        if body.startswith("#") or body == "<asynchronous suspension>":
            in_stack = True
            out.append(ln)
            continue
        if in_stack or extra >= preamble or ln.startswith("### ") or "Unhandled Exception" in ln:
            break
        extra += 1
        out.append(ln)
    if not in_stack:
        return out[:1]
    return out


def _unhandled_message(line: str) -> str:
    body = strip_prefix(line)
    at = body.find("Unhandled Exception")
    return body[at:] if at >= 0 else body


def _error_text(message: str) -> str:
    """'Unhandled Exception: Bad state: x' -> 'Bad state: x' (used to match the same event elsewhere)."""
    return message.partition("Unhandled Exception:")[2].strip()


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
        elif "Unhandled Exception" in line:
            add("unhandled_exception", i, _unhandled_message(line), _stack_context(lines, i))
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
    # One event, one finding: if a framework report (SMK-12) carries the same error text as an
    # "Unhandled Exception" (SMK-13), keep only the more specific unhandled-exception match.
    errors = [e for e in (_error_text(m.message) for m in found["unhandled_exception"]) if e]
    if errors:
        found["flutter_error"] = [
            m
            for m in found["flutter_error"]
            if not any(e in m.message or any(e in c for c in m.context) for e in errors)
        ]
    return found


_CONFIDENCE = {"crash": 0.98, "anr": 0.95, "overflow": 0.95, "flutter_error": 0.9, "unhandled_exception": 0.95}


def finding_kind(match: LogMatch) -> FindingKind:
    return FindingKind.CONFIRMED_DEFECT if match.confirmed else FindingKind.SUSPECTED_DEFECT


def confidence(match: LogMatch) -> float:
    if not match.confirmed:
        return 0.6
    return _CONFIDENCE[match.rule_id]
