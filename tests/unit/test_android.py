from pathlib import Path

import pytest

from flutter_qa.devices.adb import AdbClient
from flutter_qa.devices.android import (
    AndroidController,
    AndroidLogCapture,
    boot_avd,
    escape_input_text,
    parse_foreground,
    parse_wm,
    resolve_target,
    running_emulators,
    shutdown_self_booted,
)
from flutter_qa.devices.base import DeviceError, NotSelfBooted
from flutter_qa.run.artifacts import SelfBootRegistry
from flutter_qa.util.proc import ProcError
from tests.unit.fakes import FakeAdb

PKG = "dev.flutterqa.fixture"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 10


def ctl(fake: FakeAdb, registry: SelfBootRegistry | None = None) -> AndroidController:
    return AndroidController(fake, PKG, registry=registry, sleep=lambda s: None)  # type: ignore[arg-type]


def test_parse_foreground_real_dumpsys(fixtures: Path) -> None:
    fg = parse_foreground((fixtures / "dumpsys/activities_fixture_foreground.txt").read_text())
    assert fg is not None and fg[0] == PKG and fg[1] == ".MainActivity"
    assert fg[2].startswith("topResumedActivity=")
    other = parse_foreground((fixtures / "dumpsys/activities_launcher_foreground.txt").read_text())
    assert other is not None and other[0] == "com.google.android.apps.nexuslauncher"
    assert parse_foreground("nothing here") is None
    legacy = "  mResumedActivity: ActivityRecord{abc u0 com.a.b/com.a.b.Main t3}"
    assert parse_foreground(legacy) == ("com.a.b", "com.a.b.Main", legacy.strip())


def test_is_foreground_uses_dumpsys(fixtures: Path) -> None:
    fake = FakeAdb(
        responses={"dumpsys activity activities": (fixtures / "dumpsys/activities_fixture_foreground.txt").read_text()}
    )
    ok, line = ctl(fake).is_foreground()
    assert ok and "dev.flutterqa.fixture/.MainActivity" in line
    assert ("shell", "dumpsys", "activity", "activities") in fake.calls
    ok2, why = ctl(FakeAdb()).is_foreground()
    assert not ok2 and "no resumed activity" in why


def test_exact_adb_args() -> None:
    fake = FakeAdb(
        responses={
            "monkey": "  bash arg: -p\nEvents injected: 1\n## Network stats",
            "pm clear": "Success",
            "install": "Performing Streamed Install\nSuccess",
            "pidof": "4321\n",
        },
        exec_data={"screencap -p": PNG},
    )
    c = ctl(fake)
    assert "Success" in c.install(Path("/tmp/app.apk"))
    assert "Events injected: 1" in c.launch()
    c.stop()
    assert c.reset() == "Success"
    c.uninstall()
    assert c.pid() == 4321
    assert c.screenshot() == PNG
    c.tap(10, 20)
    c.long_press(30, 40)
    c.swipe(1, 2, 3, 4, 250)
    c.type_text("hi there")
    c.back()
    assert fake.calls == [
        ("install", str(Path("/tmp/app.apk"))),
        ("shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1"),
        ("shell", "am", "force-stop", PKG),
        ("shell", "pm", "clear", PKG),
        ("uninstall", PKG),
        ("shell", "pidof", PKG),
        ("exec-out", "screencap", "-p"),
        ("shell", "input", "tap", "10", "20"),
        ("shell", "input", "swipe", "30", "40", "30", "40", "1500"),
        ("shell", "input", "swipe", "1", "2", "3", "4", "250"),
        ("shell", "input", "text", "hi%sthere"),
        ("shell", "input", "keyevent", "4"),
    ]


def test_failures_raise_device_error() -> None:
    c = ctl(
        FakeAdb(
            responses={
                "install": "Failure [INSTALL_FAILED_INVALID_APK]",
                "monkey": "** No activities found",
                "pm clear": "Failed",
            }
        )
    )
    with pytest.raises(DeviceError, match="INSTALL_FAILED_INVALID_APK"):
        c.install(Path("/tmp/app.apk"))
    with pytest.raises(DeviceError, match="could not launch"):
        c.launch()
    with pytest.raises(DeviceError, match="pm clear"):
        c.reset()
    with pytest.raises(DeviceError, match="PNG"):
        ctl(FakeAdb(exec_data={"screencap -p": b"not png"})).screenshot()
    assert ctl(FakeAdb(responses={"pidof": ""})).pid() is None
    with pytest.raises(ValueError):
        AndroidController(FakeAdb(serial=""), PKG)  # type: ignore[arg-type]


def test_hierarchy_retries_then_reason() -> None:
    fake = FakeAdb(responses={"uiautomator dump": "ERROR: could not get idle state."})
    snap = ctl(fake).hierarchy()
    assert snap.xml is None and snap.root is None and snap.attempts == 3
    assert snap.reason is not None and "could not get idle state" in snap.reason
    assert sum(1 for c in fake.calls if c[:3] == ("shell", "uiautomator", "dump")) == 3


def test_hierarchy_dump_and_cat(fixtures: Path) -> None:
    xml = (fixtures / "uiautomator/qa_small_home.xml").read_bytes()
    fake = FakeAdb(
        responses={"uiautomator dump": "UI hierchary dumped to: /sdcard/flutter-qa-window.xml"},
        exec_data={"cat /sdcard/flutter-qa-window.xml": xml},
    )
    snap = ctl(fake).hierarchy()
    assert snap.root is not None and snap.attempts == 1 and snap.reason is None
    assert ("shell", "uiautomator", "dump", "/sdcard/flutter-qa-window.xml") in fake.calls
    assert ("exec-out", "cat", "/sdcard/flutter-qa-window.xml") in fake.calls


def test_hierarchy_other_failures() -> None:
    bad = FakeAdb(
        responses={"uiautomator dump": "UI hierchary dumped to: x"},
        exec_data={"cat /sdcard/flutter-qa-window.xml": b"junk"},
    )
    assert "no <hierarchy>" in (ctl(bad).hierarchy().reason or "")
    assert "no output" in (ctl(FakeAdb()).hierarchy().reason or "")

    class Boom(FakeAdb):
        def shell(self, *args: str, timeout_s: float = 30.0):  # type: ignore[no-untyped-def]
            raise ProcError("adb died")

    assert ctl(Boom()).hierarchy().reason == "adb died"


def test_log_capture_args() -> None:
    fake = FakeAdb(
        responses={
            "-b system": "x ActivityManager: Start proc 1:dev.flutterqa.fixture\ny other\n",
            "-b crash": "--------- beginning of crash",
            "--pid": "app line",
        }
    )
    cap = ctl(fake).start_log_capture()
    assert isinstance(cap, AndroidLogCapture)
    cap.pid = 4321
    text = cap.collect()
    assert fake.calls[0] == ("cmd", "logcat", "-c")
    assert ("cmd", "logcat", "-d", "-v", "threadtime", "--pid", "4321") in fake.calls
    assert ("cmd", "logcat", "-d", "-b", "crash", "-v", "threadtime") in fake.calls
    assert "### logcat main/system (pid 4321)" in text and "app line" in text
    assert "Start proc" in text and "y other" not in text
    cap.pid = None
    assert "pid unknown" in cap.collect()


def test_device_info_and_wm() -> None:
    fake = FakeAdb(
        responses={
            "get-state": "device",
            "ro.product.model": "sdk_gphone64_x86_64",
            "ro.build.version.release": "16",
            "ro.build.version.sdk": "36",
            "wm size": "Physical size: 720x1280",
            "wm density": "Physical density: 320",
            "sys.boot_completed": "1",
        }
    )
    c = ctl(fake)
    info = c.device_info()
    assert info.name == "qa_small (sdk_gphone64_x86_64)" and info.os_version == "Android 16 (API 36)"
    assert (info.width_px, info.height_px, info.density, info.width_dp) == (720, 1280, 320, 360.0)
    assert c.boot_completed()
    assert parse_wm(
        "Physical size: 1080x2400\nOverride size: 720x1600", "Physical density: 420\nOverride density: 320"
    ) == (720, 1600, 320)
    assert parse_wm("", "") == (None, None, None)


def test_escape_input_text() -> None:
    assert escape_input_text("a b&c'd") == "a%sb\\&c\\'d"


def test_shutdown_refuses_non_self_booted(tmp_path: Path) -> None:
    reg = SelfBootRegistry(tmp_path)
    fake = FakeAdb()
    with pytest.raises(NotSelfBooted):
        ctl(fake, reg).shutdown()
    with pytest.raises(NotSelfBooted):
        ctl(fake, None).shutdown()
    assert not any(c[0] == "emu" for c in fake.calls)


def test_shutdown_self_booted(tmp_path: Path) -> None:
    reg = SelfBootRegistry(tmp_path)
    reg.add("emulator-5554", "qa_small", 1)
    fake = FakeAdb()
    assert "emu kill" in ctl(fake, reg).shutdown()
    assert ("emu", "kill") in fake.calls and reg.entries() == []


def test_shutdown_refuses_when_serial_now_runs_another_avd(tmp_path: Path) -> None:
    reg = SelfBootRegistry(tmp_path)
    reg.add("emulator-5554", "qa_small", 1)
    fake = FakeAdb(avd="Pixel_9")
    with pytest.raises(NotSelfBooted, match="Pixel_9"):
        shutdown_self_booted(fake, reg, "emulator-5554")  # type: ignore[arg-type]
    assert ("emu", "kill") not in fake.calls


def test_shutdown_when_gone(tmp_path: Path) -> None:
    reg = SelfBootRegistry(tmp_path)
    reg.add("emulator-5556", "qa_small", 1)
    msg = shutdown_self_booted(FakeAdb(devices=[]), reg, "emulator-5556")  # type: ignore[arg-type]
    assert "no longer running" in msg and reg.entries() == []


def test_resolve_target(tmp_path: Path) -> None:
    reg = SelfBootRegistry(tmp_path)
    one = FakeAdb()
    assert resolve_target("auto", one, reg) == ("emulator-5554", None)  # type: ignore[arg-type]
    assert resolve_target("emulator-5554", one, reg) == ("emulator-5554", None)  # type: ignore[arg-type]
    assert resolve_target("qa_small", one, reg) == ("emulator-5554", None)  # type: ignore[arg-type]
    serial, why = resolve_target("emulator-5560", one, reg)  # type: ignore[arg-type]
    assert serial is None and why is not None and "not connected" in why
    serial, why = resolve_target("Pixel_9", one, reg)  # type: ignore[arg-type]
    assert serial is None and why is not None and "--boot Pixel_9" in why
    none = FakeAdb(devices=[])
    serial, why = resolve_target("auto", none, reg)  # type: ignore[arg-type]
    assert serial is None and why is not None and "no Android device" in why
    off = FakeAdb(devices=[("emulator-5554", "offline")])
    assert resolve_target("emulator-5554", off, reg)[1] == "device emulator-5554 is 'offline', not ready"  # type: ignore[arg-type]
    two = FakeAdb(devices=[("emulator-5554", "device"), ("emulator-5556", "device")])
    serial, why = resolve_target("auto", two, reg)  # type: ignore[arg-type]
    assert serial is None and why is not None and "several devices" in why
    reg.add("emulator-5556", "qa_small", 1)
    assert resolve_target("auto", two, reg) == ("emulator-5556", None)  # type: ignore[arg-type]

    class Broken(FakeAdb):
        def devices(self) -> list[tuple[str, str]]:
            raise ProcError("tool not found: adb")

    serial, why = resolve_target("auto", Broken(), reg)  # type: ignore[arg-type]
    assert serial is None and why is not None and "adb is not usable" in why


class FakeProcess:
    def __init__(self, exited: bool = False) -> None:
        self.pid = 999
        self.returncode = 1 if exited else None
        self.terminated = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


def test_boot_avd_registers_self_booted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("flutter_qa.devices.android.require_tool", lambda tool, sdk=None: "/sdk/emulator/emulator")
    reg = SelfBootRegistry(tmp_path)
    state = {"n": 0}

    class Adb(FakeAdb):
        def devices(self) -> list[tuple[str, str]]:
            state["n"] += 1
            return [] if state["n"] <= 2 else [("emulator-5554", "device")]

    adb = Adb(responses={"sys.boot_completed": "1"})
    spawned: list[list[str]] = []

    def spawn(args: list[str], *, log_path: Path) -> FakeProcess:
        spawned.append(args)
        return FakeProcess()

    clock = Clock()
    res = boot_avd(
        "qa_small",
        registry=reg,
        headless=True,
        adb=adb,
        spawn=spawn,  # type: ignore[arg-type]
        list_avds_fn=lambda: ["qa_small", "Pixel_9"],
        sleep=clock.sleep,
        clock=clock,
    )
    assert res.self_booted and res.serial == "emulator-5554"
    assert spawned == [
        [
            "/sdk/emulator/emulator",
            "-avd",
            "qa_small",
            "-no-snapshot-save",
            "-no-boot-anim",
            "-gpu",
            "host",
            "-memory",
            "2048",
            "-no-window",
        ]
    ]
    assert reg.get("emulator-5554") is not None


def test_boot_avd_reuses_running_without_registering(tmp_path: Path) -> None:
    reg = SelfBootRegistry(tmp_path)
    res = boot_avd(
        "qa_small",
        registry=reg,
        adb=FakeAdb(),
        list_avds_fn=lambda: ["qa_small"],  # type: ignore[arg-type]
        spawn=lambda *a, **k: pytest.fail("must not spawn"),
    )
    assert not res.self_booted and reg.entries() == []
    with pytest.raises(DeviceError, match="not found"):
        boot_avd("nope", registry=reg, adb=FakeAdb(), list_avds_fn=lambda: ["qa_small"])  # type: ignore[arg-type]


def test_boot_avd_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("flutter_qa.devices.android.require_tool", lambda tool, sdk=None: "/sdk/emulator/emulator")
    reg = SelfBootRegistry(tmp_path)
    proc = FakeProcess()
    clock = Clock()
    with pytest.raises(DeviceError, match="did not appear"):
        boot_avd(
            "qa_small",
            registry=reg,
            adb=FakeAdb(devices=[]),
            list_avds_fn=lambda: ["qa_small"],  # type: ignore[arg-type]
            spawn=lambda *a, **k: proc,
            sleep=clock.sleep,
            clock=clock,
            timeout_s=10,
        )
    assert proc.terminated and reg.entries() == []
    with pytest.raises(DeviceError, match="exited with code 1"):
        boot_avd(
            "qa_small",
            registry=reg,
            adb=FakeAdb(devices=[]),
            list_avds_fn=lambda: ["qa_small"],  # type: ignore[arg-type]
            spawn=lambda *a, **k: FakeProcess(exited=True),
        )


def test_running_emulators_and_adb_client_args() -> None:
    calls: list[list[str]] = []

    def run(args: list[str], *, timeout_s: float) -> object:
        from flutter_qa.util.proc import ProcResult

        calls.append(args)
        out = {
            "devices": "List of devices attached\nemulator-5554\tdevice\nR58M\tdevice\n\n",
            "emu avd name": "qa_small\nOK\n",
            "getprop": "1\n",
        }
        key = next((k for k in out if k in " ".join(args)), None)
        return ProcResult(args, 0, out.get(key, "") if key else "", "", 0.0)

    adb = AdbClient(None, adb_path="/sdk/platform-tools/adb", run_fn=run)  # type: ignore[arg-type]
    assert running_emulators(adb) == {"emulator-5554": "qa_small"}
    one = adb.for_serial("emulator-5554")
    one.install("/tmp/a.apk")
    one.uninstall(PKG)
    one.shell("pm", "clear", PKG)
    assert one.wait_for_boot(timeout_s=1)
    assert ["/sdk/platform-tools/adb", "-s", "emulator-5554", "install", "-r", "-t", "/tmp/a.apk"] in calls
    assert ["/sdk/platform-tools/adb", "-s", "emulator-5554", "uninstall", PKG] in calls
    assert ["/sdk/platform-tools/adb", "-s", "emulator-5554", "shell", "pm", "clear", PKG] in calls
    assert ["/sdk/platform-tools/adb", "-s", "emulator-5554", "emu", "avd", "name"] in calls
    assert ["/sdk/platform-tools/adb", "-s", "emulator-5554", "shell", "getprop", "sys.boot_completed"] in calls
    assert AdbClient("R58M", adb_path="/x", run_fn=run).avd_name() is None  # type: ignore[arg-type]
