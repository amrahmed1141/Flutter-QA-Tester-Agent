import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from flutter_qa.devices.base import DeviceError, DeviceInfo, HierarchySnapshot
from flutter_qa.devices.hierarchy import parse_hierarchy
from flutter_qa.engines.smoke import SmokeEngine
from flutter_qa.report.models import Severity, Status, Verdict
from flutter_qa.run.artifacts import ArtifactStore
from flutter_qa.run.context import Action, RunContext, SmokeTimings
from flutter_qa.run.runner import execute

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def png(color: str) -> bytes:
    import io

    buf = io.BytesIO()
    Image.new("RGB", (36, 64), color).save(buf, format="PNG")
    return buf.getvalue()


class FakeCap:
    def __init__(self, text: str) -> None:
        self.text = text
        self.pid: int | None = None

    def collect(self) -> str:
        return self.text


class FakeController:
    serial = "emulator-5554"
    package = "dev.flutterqa.fixture"

    def __init__(
        self,
        log: str,
        *,
        fg_after: int = 1,
        frames: list[str] | None = None,
        install_error: Exception | None = None,
        launch_error: Exception | None = None,
        hierarchy_ok: bool = True,
    ) -> None:
        self.log = log
        self.fg_after = fg_after
        self.fg_calls = 0
        self.frames: Iterator[str] = iter(frames or ["white", "white"])
        self.install_error = install_error
        self.launch_error = launch_error
        self.hierarchy_ok = hierarchy_ok
        self.actions: list[tuple[str, int, int]] = []
        self.reset_called = False

    def device_info(self) -> DeviceInfo:
        return DeviceInfo("emulator-5554", "android", "qa_small (sdk)", "Android 16 (API 36)", 720, 1280, 320, "device")

    def boot_completed(self) -> bool:
        return True

    def install(self, apk: Path) -> str:
        if self.install_error:
            raise self.install_error
        return "Performing Streamed Install\nSuccess"

    def reset(self) -> str:
        self.reset_called = True
        return "Success"

    def start_log_capture(self) -> FakeCap:
        return FakeCap(self.log)

    def launch(self) -> str:
        if self.launch_error:
            raise self.launch_error
        return "Events injected: 1"

    def pid(self) -> int | None:
        return 4321

    def is_foreground(self) -> tuple[bool, str]:
        self.fg_calls += 1
        return (
            self.fg_calls >= self.fg_after,
            "topResumedActivity=ActivityRecord{1 u0 dev.flutterqa.fixture/.MainActivity t1}",
        )

    def screenshot(self) -> bytes:
        return png(next(self.frames, "white"))

    def hierarchy(self) -> HierarchySnapshot:
        if not self.hierarchy_ok:
            return HierarchySnapshot(None, None, "uiautomator: could not get idle state (UI kept animating)", 3)
        xml = (FIX / "uiautomator/qa_small_home.xml").read_text()
        return HierarchySnapshot(xml, parse_hierarchy(xml), None, 1)

    def tap(self, x: int, y: int) -> None:
        self.actions.append(("tap", x, y))

    def long_press(self, x: int, y: int, duration_ms: int = 1500) -> None:
        self.actions.append(("long", x, y))


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


def make_ctx(
    tmp_path: Path,
    controller: object | None,
    *,
    actions: list[Action] | None = None,
    reset: bool = False,
    reason: str | None = None,
) -> RunContext:
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"apk")
    clock = Clock()
    run_id = "20261227-100000-fixture"
    return RunContext(
        run_id=run_id,
        app_name="fixture",
        package="dev.flutterqa.fixture",
        apk=apk,
        environment="test",
        artifacts=ArtifactStore(tmp_path / "runs" / run_id),
        controller=controller,  # type: ignore[arg-type]
        device_reason=reason,
        reset=reset,
        actions=actions or [],
        timings=SmokeTimings(),
        sleep=clock.sleep,
        clock=clock,
        started_at=datetime.now(UTC),
    )


def log(name: str) -> str:
    return (FIX / "logcat" / name).read_text()


def test_clean_run_all_passed_with_evidence(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path, FakeController(log("clean_run.txt"), fg_after=3, frames=["red", "blue", "blue"]))
    report = execute(ctx, SmokeEngine())
    assert report.verdict == Verdict.PASSED
    assert [c.id for c in report.cases] == [f"SMK-{i:02d}" for i in range(1, 14)]
    assert all(c.status == Status.PASSED and c.evidence for c in report.cases)
    assert report.findings == []
    run = ctx.artifacts.run_dir
    for name in (
        "run.json",
        "steps.jsonl",
        "screens/001.png",
        "hierarchy/001.xml",
        "logs/logcat.txt",
        "report.json",
        "report.md",
    ):
        assert (run / name).is_file(), name
    assert len((run / "steps.jsonl").read_text().splitlines()) == 13
    shot = (run / "screens/001.png").read_bytes()
    assert hashlib.sha256(shot).hexdigest() == hashlib.sha256(png("blue")).hexdigest()
    assert report.coverage.semantics_ratio == 1.0
    assert '"verdict": "passed"' in (run / "run.json").read_text()


def test_crash_run_failed_critical(tmp_path: Path) -> None:
    ctl = FakeController(log("crash_run.txt"))
    ctx = make_ctx(tmp_path, ctl, actions=[Action.parse("long-press:appbar_title")])
    report = execute(ctx, SmokeEngine())
    assert report.verdict == Verdict.FAILED
    case = {c.id: c for c in report.cases}
    assert case["SMK-A01"].status == Status.PASSED and ctl.actions == [("long", 202, 192)]
    assert case["SMK-09"].status == Status.FAILED
    crit = [f for f in report.findings if f.severity == Severity.CRITICAL]
    assert len(crit) == 1 and crit[0].id == "QA-20261227-100000-fixture-001" and crit[0].category == "crash"
    assert crit[0].steps[-1] == "long-press 'appbar_title'" and crit[0].screenshot == "screens/002.png"
    order = [c.id for c in report.cases]
    assert order.index("SMK-A01") < order.index("SMK-08") < order.index("SMK-09")
    md = (ctx.artifacts.run_dir / "report.md").read_text()
    assert "[CRITICAL] crash" in md and "planted crash" in md


def test_unhandled_run_high_finding(tmp_path: Path) -> None:
    ctl = FakeController(log("unhandled_run.txt"))
    report = execute(make_ctx(tmp_path, ctl, actions=[Action.parse("tap:throw_unhandled")]), SmokeEngine())
    assert report.verdict == Verdict.FAILED
    case = {c.id: c for c in report.cases}
    assert case["SMK-A01"].status == Status.FAILED  # the home fixture XML predates the throw_unhandled tile
    assert case["SMK-13"].status == Status.FAILED and case["SMK-09"].status == Status.PASSED
    f = [f for f in report.findings if f.category == "dart-unhandled-exception"]
    assert len(f) == 1 and f[0].severity == Severity.HIGH and "seeded unhandled exception" in f[0].actual
    assert any("#0" in line for line in f[0].logs)


def test_overflow_run_medium_finding(tmp_path: Path) -> None:
    ctl = FakeController(log("overflow_run.txt"))
    report = execute(make_ctx(tmp_path, ctl, actions=[Action.parse("tap:open_overflow")]), SmokeEngine())
    f = [f for f in report.findings if f.category == "layout-overflow"]
    assert len(f) == 1 and f[0].severity == Severity.MEDIUM
    assert {c.id: c for c in report.cases}["SMK-11"].status == Status.FAILED
    assert ctl.actions == [("tap", 360, 320)]


def test_no_device_all_blocked(tmp_path: Path) -> None:
    report = execute(make_ctx(tmp_path, None, reason="no Android device"), SmokeEngine())
    assert report.verdict == Verdict.BLOCKED
    assert all(c.status == Status.BLOCKED and c.reason == "no Android device" for c in report.cases)
    assert len(report.cases) == 13


def test_reset_case_and_missing_action_node(tmp_path: Path) -> None:
    ctl = FakeController(log("clean_run.txt"))
    report = execute(make_ctx(tmp_path, ctl, reset=True, actions=[Action.parse("tap:nope")]), SmokeEngine())
    case = {c.id: c for c in report.cases}
    assert ctl.reset_called and case["SMK-02R"].status == Status.PASSED
    assert case["SMK-A01"].status == Status.FAILED and report.verdict == Verdict.FAILED


def test_install_failure_skips_rest(tmp_path: Path) -> None:
    ctl = FakeController("", install_error=DeviceError("adb install failed: INSTALL_FAILED_INVALID_APK"))
    report = execute(make_ctx(tmp_path, ctl), SmokeEngine())
    case = {c.id: c for c in report.cases}
    assert case["SMK-02"].status == Status.FAILED
    assert case["SMK-03"].status == Status.NOT_EXECUTED and case["SMK-03"].reason == "skipped: install failed"


def test_launch_failure_still_scans(tmp_path: Path) -> None:
    ctl = FakeController(log("crash_run.txt"), launch_error=DeviceError("monkey could not launch"))
    report = execute(make_ctx(tmp_path, ctl), SmokeEngine())
    case = {c.id: c for c in report.cases}
    assert case["SMK-04"].status == Status.NOT_EXECUTED
    assert case["SMK-08"].status == Status.PASSED and case["SMK-09"].status == Status.FAILED


def test_foreground_timeout_idle_timeout_and_no_hierarchy(tmp_path: Path) -> None:
    frames = [f"#{i:02x}{i:02x}{i:02x}" for i in range(40)]
    ctl = FakeController(log("clean_run.txt"), fg_after=999, frames=frames, hierarchy_ok=False)
    report = execute(make_ctx(tmp_path, ctl), SmokeEngine())
    case = {c.id: c for c in report.cases}
    assert case["SMK-04"].status == Status.FAILED and "not in foreground after 20 s" in case["SMK-04"].actual
    assert case["SMK-05"].status == Status.FAILED
    assert case["SMK-07"].status == Status.BLOCKED and "could not get idle state" in (case["SMK-07"].reason or "")
    assert report.verdict == Verdict.FAILED


def test_missing_apk_blocks(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path, FakeController(""))
    ctx.apk = tmp_path / "missing.apk"
    ok, why = SmokeEngine().available(ctx)
    assert not ok and "APK not found" in why
