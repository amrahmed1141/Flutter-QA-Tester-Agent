"""Android device controller and emulator lifecycle (boot / self-booted shutdown)."""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from flutter_qa.devices.adb import AdbClient, SdkLocation, find_sdk, parse_avd_list, require_tool
from flutter_qa.devices.base import DeviceError, DeviceInfo, HierarchySnapshot, NotSelfBooted
from flutter_qa.devices.hierarchy import HierarchyParseError, parse_hierarchy
from flutter_qa.run.artifacts import SelfBootRegistry
from flutter_qa.util import proc
from flutter_qa.util.proc import ProcError

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
DUMP_PATH = "/sdcard/flutter-qa-window.xml"
LAUNCHER = "android.intent.category.LAUNCHER"

_RESUMED_RE = re.compile(
    r"(topResumedActivity|mResumedActivity|ResumedActivity|mFocusedApp)\s*[:=]\s*"
    r"ActivityRecord\{[^}]*?\s([A-Za-z][\w.]*)/([\w.$]+)"
)
_PREFERENCE = ("topResumedActivity", "mResumedActivity", "ResumedActivity", "mFocusedApp")
_SIZE_RE = re.compile(r"(Physical|Override) size:\s*(\d+)x(\d+)")
_DENSITY_RE = re.compile(r"(Physical|Override) density:\s*(\d+)")


def parse_foreground(dumpsys: str) -> tuple[str, str, str] | None:
    """Return (package, activity, source line) of the resumed activity in ``dumpsys activity activities``."""
    found: dict[str, tuple[str, str, str]] = {}
    for line in dumpsys.splitlines():
        m = _RESUMED_RE.search(line)
        if m and m.group(1) not in found:
            found[m.group(1)] = (m.group(2), m.group(3), line.strip())
    for key in _PREFERENCE:
        if key in found:
            return found[key]
    return None


def parse_wm(size_out: str, density_out: str) -> tuple[int | None, int | None, int | None]:
    """Parse ``wm size`` / ``wm density``; an Override value wins over Physical."""
    w = h = d = None
    for m in _SIZE_RE.finditer(size_out):
        if w is None or m.group(1) == "Override":
            w, h = int(m.group(2)), int(m.group(3))
    for m in _DENSITY_RE.finditer(density_out):
        if d is None or m.group(1) == "Override":
            d = int(m.group(2))
    return w, h, d


_INPUT_SPECIAL = set("\\'\"`$&|;<>()*?!#~[]{}")


def escape_input_text(text: str) -> str:
    """Escape text for ``adb shell input text`` (spaces become %s)."""
    out = []
    for ch in text:
        if ch == " ":
            out.append("%s")
        elif ch in _INPUT_SPECIAL:
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


class AndroidLogCapture:
    """``logcat -c`` at start; at collect: the app's pid (threadtime) + crash buffer + ANR lines."""

    def __init__(self, adb: AdbClient, package: str) -> None:
        self.adb = adb
        self.package = package
        self.pid: int | None = None

    def start(self) -> None:
        self.adb.cmd("logcat", "-c", timeout_s=20.0)

    def collect(self) -> str:
        sections: list[str] = []
        if self.pid is not None:
            main = self.adb.cmd("logcat", "-d", "-v", "threadtime", "--pid", str(self.pid), timeout_s=60.0)
            sections.append(f"### logcat main/system (pid {self.pid})\n{main.stdout.rstrip()}")
        else:
            main = self.adb.cmd("logcat", "-d", "-v", "threadtime", timeout_s=60.0)
            sections.append(f"### logcat main/system (app pid unknown: unfiltered)\n{main.stdout.rstrip()}")
        crash = self.adb.cmd("logcat", "-d", "-b", "crash", "-v", "threadtime", timeout_s=60.0)
        sections.append(f"### logcat crash buffer\n{crash.stdout.rstrip()}")
        system = self.adb.cmd("logcat", "-d", "-b", "system", "-v", "threadtime", timeout_s=60.0)
        mine = [ln for ln in system.stdout.splitlines() if self.package in ln]
        sections.append(f"### logcat system buffer (lines mentioning {self.package})\n" + "\n".join(mine))
        return "\n".join(sections) + "\n"


class AndroidController:
    """DeviceController for one adb serial and one configured package."""

    platform = "android"

    def __init__(
        self,
        adb: AdbClient,
        package: str,
        *,
        registry: SelfBootRegistry | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not adb.serial:
            raise ValueError("AndroidController needs an adb serial")
        self.adb = adb
        self.package = package
        self.registry = registry
        self._sleep = sleep
        self._log: AndroidLogCapture | None = None

    @property
    def serial(self) -> str:
        assert self.adb.serial is not None
        return self.adb.serial

    # -- app lifecycle (only ever for self.package) -------------------------------------------
    def install(self, apk: Path) -> str:
        res = self.adb.install(apk)
        out = res.output.strip()
        if not res.ok or "Success" not in out:
            raise DeviceError(f"adb install failed: {out.splitlines()[-1] if out else res.code}")
        return out

    def uninstall(self) -> str:
        return self.adb.uninstall(self.package).output.strip()

    def launch(self) -> str:
        res = self.adb.shell("monkey", "-p", self.package, "-c", LAUNCHER, "1", timeout_s=60.0)
        out = res.output.strip()
        if "Events injected: 1" not in out:
            raise DeviceError(f"monkey could not launch {self.package}: {out.splitlines()[-1] if out else ''}")
        return out

    def stop(self) -> str:
        return self.adb.shell("am", "force-stop", self.package).output.strip()

    def reset(self) -> str:
        res = self.adb.shell("pm", "clear", self.package, timeout_s=60.0)
        out = res.output.strip()
        if "Success" not in out:
            raise DeviceError(f"pm clear {self.package} failed: {out}")
        return out

    def is_foreground(self) -> tuple[bool, str]:
        out = self.adb.shell("dumpsys", "activity", "activities", timeout_s=30.0).stdout
        fg = parse_foreground(out)
        if fg is None:
            return False, "no resumed activity found in dumpsys"
        return fg[0] == self.package, fg[2]

    def pid(self) -> int | None:
        res = self.adb.shell("pidof", self.package, timeout_s=15.0)
        first = res.stdout.strip().split()
        return int(first[0]) if first and first[0].isdigit() else None

    # -- evidence ---------------------------------------------------------------------------
    def screenshot(self) -> bytes:
        data = self.adb.exec_out("screencap", "-p", timeout_s=30.0)
        if not data.startswith(PNG_MAGIC):
            raise DeviceError("screencap did not return a PNG")
        return data

    def hierarchy(self, attempts: int = 3) -> HierarchySnapshot:
        reason = "uiautomator dump failed"
        for attempt in range(1, attempts + 1):
            try:
                res = self.adb.shell("uiautomator", "dump", DUMP_PATH, timeout_s=60.0)
            except ProcError as exc:
                reason = str(exc)
                self._sleep(1.0)
                continue
            out = res.output.strip()
            if "could not get idle state" in out.lower():
                reason = "uiautomator: could not get idle state (UI kept animating)"
                self._sleep(1.0)
                continue
            if "dumped to" not in out:
                reason = f"uiautomator dump: {out or 'no output'}"
                self._sleep(1.0)
                continue
            xml = self.adb.exec_out("cat", DUMP_PATH, timeout_s=30.0).decode("utf-8", errors="replace")
            try:
                root = parse_hierarchy(xml)
            except HierarchyParseError as exc:
                reason = str(exc)
                self._sleep(1.0)
                continue
            return HierarchySnapshot(xml=xml, root=root, reason=None, attempts=attempt)
        return HierarchySnapshot(xml=None, root=None, reason=reason, attempts=attempts)

    # -- input ------------------------------------------------------------------------------
    def tap(self, x: int, y: int) -> None:
        self.adb.shell("input", "tap", str(x), str(y))

    def long_press(self, x: int, y: int, duration_ms: int = 1500) -> None:
        self.adb.shell("input", "swipe", str(x), str(y), str(x), str(y), str(duration_ms))

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        self.adb.shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms))

    def type_text(self, text: str) -> None:
        self.adb.shell("input", "text", escape_input_text(text))

    def back(self) -> None:
        self.adb.shell("input", "keyevent", "4")

    # -- logs / info ------------------------------------------------------------------------
    def start_log_capture(self) -> AndroidLogCapture:
        cap = AndroidLogCapture(self.adb, self.package)
        cap.start()
        self._log = cap
        return cap

    def boot_completed(self) -> bool:
        return self.adb.getprop("sys.boot_completed") == "1"

    def device_info(self) -> DeviceInfo:
        state = self.adb.cmd("get-state", timeout_s=15.0).stdout.strip() or "unknown"
        model = self.adb.getprop("ro.product.model")
        release = self.adb.getprop("ro.build.version.release")
        sdk = self.adb.getprop("ro.build.version.sdk")
        size = self.adb.shell("wm", "size", timeout_s=15.0).stdout
        density = self.adb.shell("wm", "density", timeout_s=15.0).stdout
        w, h, d = parse_wm(size, density)
        avd = self.adb.avd_name()
        name = f"{avd} ({model})" if avd else model
        return DeviceInfo(
            id=self.serial,
            platform="android",
            name=name,
            os_version=f"Android {release} (API {sdk})",
            width_px=w,
            height_px=h,
            density=d,
            state=state,
        )

    # -- lifecycle --------------------------------------------------------------------------
    def shutdown(self) -> str:
        """``adb emu kill``, but only for an emulator flutter-qa booted itself."""
        return shutdown_self_booted(self.adb, self.registry, self.serial)


def shutdown_self_booted(adb: AdbClient, registry: SelfBootRegistry | None, serial: str) -> str:
    entry = registry.get(serial) if registry is not None else None
    if registry is None or entry is None:
        raise NotSelfBooted(f"{serial} was not booted by flutter-qa; refusing to shut it down")
    client = adb.for_serial(serial)
    online = dict(client.devices())
    if serial not in online:
        registry.remove(serial)
        return f"{serial} is no longer running; removed from the self-booted registry"
    current = client.avd_name()
    if current != entry.get("avd"):
        registry.remove(serial)
        raise NotSelfBooted(f"{serial} now runs AVD '{current}', not the self-booted '{entry.get('avd')}'; refusing")
    client.emu("kill")
    registry.remove(serial)
    return f"sent 'emu kill' to {serial} ({current})"


def list_avds(sdk: SdkLocation | None = None, run_fn: Callable[..., proc.ProcResult] | None = None) -> list[str]:
    emulator = require_tool("emulator", sdk)
    res = (run_fn or proc.run)([emulator, "-list-avds"], timeout_s=30.0)
    return parse_avd_list(res.stdout)


def running_emulators(adb: AdbClient) -> dict[str, str | None]:
    """serial -> AVD name for every emulator adb sees in state 'device'."""
    out: dict[str, str | None] = {}
    for serial, state in adb.devices():
        if serial.startswith("emulator-") and state == "device":
            out[serial] = adb.for_serial(serial).avd_name()
    return out


@dataclass
class BootResult:
    serial: str
    avd: str
    self_booted: bool
    message: str


SpawnFn = Callable[..., subprocess.Popen[bytes]]


def boot_avd(
    avd: str,
    *,
    registry: SelfBootRegistry,
    headless: bool = False,
    timeout_s: float = 240.0,
    adb: AdbClient | None = None,
    sdk: SdkLocation | None = None,
    spawn: SpawnFn | None = None,
    list_avds_fn: Callable[[], Sequence[str]] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> BootResult:
    """Boot *avd* and record it as self-booted. An already-running AVD is reused, never registered."""
    sdk = sdk or find_sdk()
    adb = adb or AdbClient(None)
    known = list(list_avds_fn() if list_avds_fn else list_avds(sdk))
    if avd not in known:
        raise DeviceError(f"AVD '{avd}' not found (known: {', '.join(known) or 'none'})")
    for running_serial, name in running_emulators(adb).items():
        if name == avd:
            return BootResult(
                running_serial,
                avd,
                False,
                f"{avd} is already running as {running_serial} (not booted by flutter-qa)",
            )
    before = {s for s, _ in adb.devices()}
    emulator = require_tool("emulator", sdk)
    args = [emulator, "-avd", avd, "-no-snapshot-save", "-no-boot-anim", "-gpu", "host", "-memory", "2048"]
    if headless:
        args.append("-no-window")
    log_path = registry.root / f"emulator-{avd}.log"
    process = (spawn or proc.spawn_daemon)(args, log_path=log_path)
    deadline = clock() + timeout_s
    serial: str | None = None
    try:
        while serial is None:
            if process.poll() is not None:
                raise DeviceError(f"emulator exited with code {process.returncode}; see {log_path}")
            for s, _state in adb.devices():
                if s.startswith("emulator-") and s not in before and adb.for_serial(s).avd_name() == avd:
                    serial = s
                    break
            if serial is None:
                if clock() >= deadline:
                    raise DeviceError(f"emulator for {avd} did not appear in adb within {timeout_s:g}s")
                sleep(2.0)
        registry.add(serial, avd, process.pid)
        remaining = max(1.0, deadline - clock())
        if not adb.for_serial(serial).wait_for_boot(timeout_s=remaining):
            raise DeviceError(f"{serial} did not finish booting within {timeout_s:g}s")
    except BaseException:
        if serial is None:
            process.terminate()
        raise
    return BootResult(serial, avd, True, f"booted {avd} as {serial} (self-booted, pid {process.pid})")


def resolve_target(spec: str, adb: AdbClient, registry: SelfBootRegistry | None) -> tuple[str | None, str | None]:
    """Map a target (auto | serial | AVD name) to an online serial, or (None, reason)."""
    try:
        devices = adb.devices()
    except ProcError as exc:
        return None, f"adb is not usable: {exc}"
    online = [s for s, st in devices if st == "device"]
    states = dict(devices)
    if spec in states:
        if states[spec] == "device":
            return spec, None
        return None, f"device {spec} is '{states[spec]}', not ready"
    if spec == "auto":
        if not online:
            return None, (
                "no Android device or emulator is connected (adb devices is empty); "
                "boot one with: flutter-qa device boot --avd qa_small"
            )
        if len(online) == 1:
            return online[0], None
        mine = [s for s in online if registry is not None and registry.get(s) is not None]
        if len(mine) == 1:
            return mine[0], None
        return None, f"several devices are connected ({', '.join(online)}); pass --device <serial>"
    if spec.startswith("emulator-") or re.fullmatch(r"[\w.:-]+:\d+", spec):
        return None, f"device {spec} is not connected"
    for serial, name in running_emulators(adb).items():
        if name == spec:
            return serial, None
    return (
        None,
        f"AVD '{spec}' is not running; start it with --boot {spec} or flutter-qa device boot --avd {spec}",
    )
