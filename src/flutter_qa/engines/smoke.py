"""Android smoke engine: install, launch, foreground, idle, evidence, log soak and scans."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image

from flutter_qa.devices.base import DeviceController, DeviceError, UiNode
from flutter_qa.devices.hierarchy import semantics_coverage, summarize
from flutter_qa.engines.base import EngineResult
from flutter_qa.engines.scanners import RULES, LogMatch, confidence, finding_kind, scan_log
from flutter_qa.report.models import Finding, Status, TestCase
from flutter_qa.run.context import Action, RunContext
from flutter_qa.util.proc import ProcError


@dataclass(frozen=True)
class CaseSpec:
    id: str
    title: str
    group: str
    expected: str


BASE_CASES: tuple[CaseSpec, ...] = (
    CaseSpec("SMK-01", "Device ready", "device", "adb state is 'device' and sys.boot_completed=1"),
    CaseSpec("SMK-02", "Install APK", "install", "adb install -r -t reports Success"),
    CaseSpec("SMK-03", "Launch app", "launch", "monkey launches the LAUNCHER activity (Events injected: 1)"),
    CaseSpec("SMK-04", "App in foreground within 20 s", "launch", "the package owns the resumed activity"),
    CaseSpec("SMK-05", "UI idle (2 equal screenshots, max 15 s)", "stability", "two consecutive identical frames"),
    CaseSpec("SMK-06", "Screenshot captured", "evidence", "a PNG screenshot is saved"),
    CaseSpec("SMK-07", "UI hierarchy captured", "evidence", "uiautomator XML is saved (or a reason)"),
    CaseSpec("SMK-08", "10 s log soak", "stability", "logcat is captured after a 10 s soak"),
)
RESET_CASE = CaseSpec("SMK-02R", "Reset app data (pm clear)", "install", "pm clear reports Success")
SCAN_CASES = tuple(CaseSpec(r.case_id, r.title, "scan", r.expected) for r in RULES)


def action_case(i: int, action: Action) -> CaseSpec:
    return CaseSpec(
        f"SMK-A{i:02d}", f"{action.kind} '{action.selector}'", "action", "the node exists and accepts input"
    )


class SmokeEngine:
    name = "smoke"

    def plan(self, ctx: RunContext) -> list[CaseSpec]:
        specs = list(BASE_CASES[:2])
        if ctx.reset:
            specs.append(RESET_CASE)
        specs += list(BASE_CASES[2:7])
        specs += [action_case(i, a) for i, a in enumerate(ctx.actions, 1)]
        specs += [BASE_CASES[7], *SCAN_CASES]
        return specs

    def available(self, ctx: RunContext) -> tuple[bool, str]:
        if ctx.controller is None:
            return False, ctx.device_reason or "no Android device available"
        if ctx.apk is None or not ctx.apk.is_file():
            return False, f"APK not found: {ctx.apk}"
        return True, ""

    def run(self, ctx: RunContext) -> EngineResult:
        return _SmokeRun(self, ctx).execute()


class _SmokeRun:
    def __init__(self, engine: SmokeEngine, ctx: RunContext) -> None:
        self.ctx = ctx
        self.specs = {s.id: s for s in engine.plan(ctx)}
        self.order = list(self.specs)
        self.engine = engine
        self.result = EngineResult(engine=engine.name)
        self.last_png: bytes | None = None
        self.last_screenshot: str | None = None
        self.root: UiNode | None = None
        self.screen = "launch screen"
        self.steps: list[str] = []

    # -- bookkeeping -------------------------------------------------------------------------
    def add(
        self,
        case_id: str,
        status: Status,
        actual: str = "",
        evidence: list[str] | None = None,
        reason: str | None = None,
    ) -> TestCase:
        spec = self.specs[case_id]
        tc = TestCase(
            id=spec.id,
            title=spec.title,
            group=spec.group,
            status=status,
            expected=spec.expected,
            actual=actual,
            evidence=evidence or [],
            reason=reason,
        )
        self.result.cases.append(tc)
        self.ctx.step(case=tc.model_dump(mode="json"))
        if self.ctx.on_case:
            self.ctx.on_case(tc)
        return tc

    def done(self, case_id: str) -> bool:
        return any(c.id == case_id for c in self.result.cases)

    def fill_rest(self, status: Status, reason: str, keep: tuple[str, ...] = ()) -> None:
        for cid in self.order:
            if not self.done(cid) and cid not in keep:
                self.add(cid, status, reason=reason)

    @property
    def c(self) -> DeviceController:
        assert self.ctx.controller is not None
        return self.ctx.controller

    # -- flow --------------------------------------------------------------------------------
    def execute(self) -> EngineResult:
        ok, why = self.engine.available(self.ctx)
        if not ok:
            self.fill_rest(Status.BLOCKED, why)
            return self.result
        if not self.device_ready():
            self.fill_rest(Status.BLOCKED, "device is not ready")
            return self.result
        if not self.install():
            self.fill_rest(Status.NOT_EXECUTED, "skipped: install failed")
            return self.result
        if self.ctx.reset:
            self.reset()
        cap = None
        try:
            cap = self.c.start_log_capture()
        except (ProcError, DeviceError) as exc:
            self.result.notes.append(f"logcat -c failed: {exc}")
        launched = self.launch()
        scan_ids = (*(s.id for s in SCAN_CASES), "SMK-08")
        if not launched:
            self.fill_rest(Status.NOT_EXECUTED, "skipped: launch failed", keep=scan_ids)
        else:
            pid = self.foreground()
            if cap is not None and pid is not None and hasattr(cap, "pid"):
                cap.pid = pid
            self.idle()
            self._refresh_pid(cap)
            self.screenshot()
            self.hierarchy()
            self._refresh_pid(cap)
            for i, action in enumerate(self.ctx.actions, 1):
                self.action(i, action)
        self._refresh_pid(cap)
        text = self.soak(cap)
        self.scan(text)
        return self.result

    def _refresh_pid(self, cap: object) -> None:
        """Record the app pid on the log capture as soon as it is known (pidof can lag the launch)."""
        if cap is None or getattr(cap, "pid", 0) is not None:
            return
        try:
            pid = self.c.pid()
        except (ProcError, DeviceError):
            return
        if pid is not None:
            cap.pid = pid  # type: ignore[attr-defined]

    def device_ready(self) -> bool:
        try:
            info = self.c.device_info()
            booted = self.c.boot_completed()
        except (ProcError, DeviceError) as exc:
            self.add("SMK-01", Status.ERROR, actual=str(exc))
            return False
        self.ctx.device = info
        evidence = [
            f"adb get-state={info.state}",
            f"sys.boot_completed={'1' if booted else '0'}",
            f"{info.name}, {info.os_version}, {info.width_px}x{info.height_px} px @ {info.density} dpi",
        ]
        if info.state == "device" and booted:
            self.add("SMK-01", Status.PASSED, actual=f"{info.id} ready", evidence=evidence)
            return True
        self.add("SMK-01", Status.FAILED, actual=f"state={info.state}, booted={booted}", evidence=evidence)
        return False

    def install(self) -> bool:
        assert self.ctx.apk is not None
        try:
            out = self.c.install(self.ctx.apk)
        except DeviceError as exc:
            self.add("SMK-02", Status.FAILED, actual=str(exc), evidence=[str(exc)])
            return False
        except ProcError as exc:
            self.add("SMK-02", Status.ERROR, actual=str(exc), evidence=[str(exc)])
            return False
        last = out.splitlines()[-1] if out else ""
        self.steps.append(f"Install {self.ctx.apk.name}")
        self.add("SMK-02", Status.PASSED, actual=last, evidence=[f"adb install -r -t {self.ctx.apk.name}: {last}"])
        return True

    def reset(self) -> None:
        try:
            out = self.c.reset()
        except (ProcError, DeviceError) as exc:
            self.add("SMK-02R", Status.FAILED, actual=str(exc), evidence=[str(exc)])
            return
        self.steps.append("Clear app data")
        self.add("SMK-02R", Status.PASSED, actual=out, evidence=[f"pm clear {self.ctx.package}: {out}"])

    def launch(self) -> bool:
        try:
            out = self.c.launch()
        except (ProcError, DeviceError) as exc:
            self.add("SMK-03", Status.FAILED, actual=str(exc), evidence=[str(exc)])
            return False
        line = next((ln.strip() for ln in out.splitlines() if "Events injected" in ln), out[-200:])
        self.steps.append("Launch app")
        self.add("SMK-03", Status.PASSED, actual=line, evidence=[f"monkey -p {self.ctx.package}: {line}"])
        return True

    def foreground(self) -> int | None:
        t = self.ctx.timings
        start = self.ctx.clock()
        pid: int | None = None
        last = ""
        while True:
            try:
                if pid is None:
                    pid = self.c.pid()
                fg, last = self.c.is_foreground()
            except (ProcError, DeviceError) as exc:
                fg, last = False, str(exc)
            elapsed = self.ctx.clock() - start
            if fg:
                if pid is None:
                    pid = self.c.pid()
                self.add(
                    "SMK-04",
                    Status.PASSED,
                    actual=f"foreground after {elapsed:.1f} s",
                    evidence=[last, f"after {elapsed:.1f} s", f"pid {pid}"],
                )
                return pid
            if elapsed >= t.foreground_s:
                self.add(
                    "SMK-04",
                    Status.FAILED,
                    actual=f"not in foreground after {t.foreground_s:g} s: {last}",
                    evidence=[last or "no resumed activity"],
                )
                return pid
            self.ctx.sleep(t.poll_s)

    def idle(self) -> None:
        t = self.ctx.timings
        start = self.ctx.clock()
        prev: str | None = None
        shots = 0
        while True:
            try:
                png = self.c.screenshot()
            except (ProcError, DeviceError) as exc:
                self.add("SMK-05", Status.ERROR, actual=str(exc))
                return
            shots += 1
            digest = hashlib.sha256(png).hexdigest()
            self.last_png = png
            elapsed = self.ctx.clock() - start
            if digest == prev:
                self.add(
                    "SMK-05",
                    Status.PASSED,
                    actual=f"idle after {elapsed:.1f} s",
                    evidence=[f"2 consecutive identical screenshots (sha256 {digest[:12]}) after {shots} captures"],
                )
                return
            prev = digest
            if elapsed >= t.idle_s:
                self.add(
                    "SMK-05",
                    Status.FAILED,
                    actual=f"screen still changing after {t.idle_s:g} s ({shots} captures)",
                    evidence=[f"{shots} screenshots, no two consecutive equal"],
                )
                return
            self.ctx.sleep(t.idle_interval_s)

    def _save_png(self, png: bytes) -> tuple[str, str]:
        path = self.ctx.artifacts.save_screenshot(png)
        with Image.open(io.BytesIO(png)) as img:
            size = f"{img.width}x{img.height} {img.format}"
        self.last_screenshot = path
        return path, size

    def screenshot(self) -> None:
        try:
            png = self.last_png or self.c.screenshot()
            path, size = self._save_png(png)
        except (ProcError, DeviceError, OSError) as exc:
            self.add("SMK-06", Status.ERROR, actual=str(exc))
            return
        self.add("SMK-06", Status.PASSED, actual=size, evidence=[path, size])

    def hierarchy(self) -> None:
        try:
            snap = self.c.hierarchy()
        except (ProcError, DeviceError) as exc:
            self.add("SMK-07", Status.ERROR, actual=str(exc))
            return
        if snap.xml is None or snap.root is None:
            self.add("SMK-07", Status.BLOCKED, actual="no hierarchy", reason=snap.reason or "unknown reason")
            return
        path = self.ctx.artifacts.save_hierarchy(snap.xml)
        self.root = snap.root
        info = summarize(snap.root)
        cov = semantics_coverage(snap.root)
        self.result.semantics = cov
        ratio = "n/a" if cov.ratio is None else f"{cov.ratio:.0%}"
        evidence = [
            path,
            f"{info['nodes']} nodes, {info['clickable']} clickable, {info['with_resource_id']} with resource-id",
            f"semantics coverage {cov.labeled}/{cov.clickable} ({ratio})",
        ]
        if info["with_text_or_label"] == 0:
            self.result.notes.append(
                "UI hierarchy has no text/labels: the Flutter semantics tree may not be exposed to uiautomator."
            )
        self.add(
            "SMK-07",
            Status.PASSED,
            actual=f"{info['nodes']} nodes (attempt {snap.attempts})",
            evidence=evidence,
        )

    def action(self, i: int, action: Action) -> None:
        cid = f"SMK-A{i:02d}"
        t = self.ctx.timings
        try:
            node = self.root.find(action.selector) if self.root else None
            if node is None:
                snap = self.c.hierarchy()
                self.root = snap.root or self.root
                node = snap.root.find(action.selector) if snap.root else None
            if node is None or node.bounds is None:
                self.add(
                    cid,
                    Status.FAILED,
                    actual=f"no node matches '{action.selector}'",
                    evidence=["searched text, content-desc and resource-id in the UI hierarchy"],
                )
                return
            x, y = node.bounds.center
            if action.kind == "tap":
                self.c.tap(x, y)
            else:
                self.c.long_press(x, y)
            self.ctx.sleep(t.action_settle_s)
            self.steps.append(f"{action.kind} '{action.selector}'")
            self.screen = f"after {action.kind} '{action.selector}'"
            evidence = [f"{action.kind} at ({x},{y}) on {node.cls} id='{node.resource_id}' label='{node.label}'"]
            try:
                png = self.c.screenshot()
                path, _ = self._save_png(png)
                evidence.append(path)
            except (ProcError, DeviceError, OSError) as exc:
                evidence.append(f"screenshot failed: {exc}")
            snap2 = self.c.hierarchy()
            if snap2.xml is not None and snap2.root is not None:
                evidence.append(self.ctx.artifacts.save_hierarchy(snap2.xml))
                self.root = snap2.root
            else:
                evidence.append(f"hierarchy after action unavailable: {snap2.reason}")
        except (ProcError, DeviceError) as exc:
            self.add(cid, Status.ERROR, actual=str(exc))
            return
        self.add(cid, Status.PASSED, actual=f"{action.kind} sent at ({x},{y})", evidence=evidence)

    def soak(self, cap: object) -> str:
        t = self.ctx.timings
        if cap is None or not hasattr(cap, "collect"):
            self.add("SMK-08", Status.ERROR, actual="log capture was not started")
            return ""
        self.ctx.sleep(t.soak_s)
        try:
            text: str = cap.collect()
        except (ProcError, DeviceError) as exc:
            self.add("SMK-08", Status.ERROR, actual=str(exc))
            return ""
        path = self.ctx.artifacts.save_log(text)
        n = len(text.splitlines())
        pid = getattr(cap, "pid", None)
        self.add(
            "SMK-08",
            Status.PASSED,
            actual=f"{n} log lines",
            evidence=[path, f"{n} lines after a {t.soak_s:g} s soak (app pid {pid})"],
        )
        return text

    def scan(self, text: str) -> None:
        if not self.done("SMK-08") or not text:
            for spec in SCAN_CASES:
                if not self.done(spec.id):
                    self.add(spec.id, Status.NOT_EXECUTED, reason="no logcat captured")
            return
        matches = scan_log(text, self.ctx.package)
        n_lines = len(text.splitlines())
        for rule in RULES:
            hits = matches[rule.id]
            if not hits:
                self.add(
                    rule.case_id,
                    Status.PASSED,
                    actual="no match",
                    evidence=[f"scanned {n_lines} lines of logs/logcat.txt: 0 matches for '{rule.needle}'"],
                )
                continue
            ids = [self.finding(rule.id, h).id for h in hits]
            self.add(
                rule.case_id,
                Status.FAILED,
                actual=f"{len(hits)} match(es): {hits[0].message[:160]}",
                evidence=[f"logs/logcat.txt line {h.line_no}" for h in hits] + ids,
            )
        debug_build = "Dart VM service is listening" in text
        framework_clean = not matches["overflow"] and not matches["flutter_error"]
        if debug_build and framework_clean:
            self.result.notes.append(
                "Debug build detected. Flutter framework errors (RenderFlex overflow, EXCEPTION CAUGHT BY) reach"
                " logcat only if the APK was built with --dart-define=flutter.inspector.structuredErrors=false;"
                " otherwise debug builds send them to the VM service and this scan cannot see them."
            )
        if not debug_build:
            self.result.notes.append(
                "No Dart VM service line in logcat (profile/release build?): RenderFlex overflow is reported only in"
                " debug builds, so the overflow scan cannot find overflows in this build."
            )
        excerpt: list[str] = []
        for f in self.result.findings[:3]:
            excerpt += f.logs[:12]
        if not excerpt:
            excerpt = [ln for ln in text.splitlines() if ln.strip()][-25:]
        self.result.log_excerpt = excerpt

    def finding(self, rule_id: str, match: LogMatch) -> Finding:
        rule = next(r for r in RULES if r.id == rule_id)
        n = len(self.result.findings) + 1
        f = Finding(
            id=f"QA-{self.ctx.run_id}-{n:03d}",
            kind=finding_kind(match),
            category=rule.category,
            severity=rule.severity,
            confidence=confidence(match),
            screen=self.screen,
            screenshot=self.last_screenshot,
            steps=list(self.steps),
            expected=rule.expected,
            actual=match.message,
            logs=match.context,
            suggested_fix=rule.suggested_fix,
            source="logcat-scanner",
            evidence=[f"logs/logcat.txt line {match.line_no}"]
            + ([self.last_screenshot] if self.last_screenshot else []),
        )
        self.result.findings.append(f)
        return f
