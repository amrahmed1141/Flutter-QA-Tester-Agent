"""Thin adb wrapper. Every call is a list-args subprocess with a timeout (util.proc)."""

from __future__ import annotations

import os
import platform
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from flutter_qa.util import proc
from flutter_qa.util.proc import ProcError, ProcResult, ToolMissing

RunFn = Callable[..., ProcResult]
BytesFn = Callable[..., proc.BytesResult]


@dataclass(frozen=True)
class SdkLocation:
    path: Path
    source: str  # "ANDROID_HOME" | "ANDROID_SDK_ROOT" | "default"


def default_sdk_path(system: str | None = None, home: Path | None = None) -> Path:
    system = system or platform.system()
    home = home or Path.home()
    if system == "Darwin":
        return home / "Library" / "Android" / "sdk"
    if system == "Windows":
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) if local else home / "AppData" / "Local"
        return base / "Android" / "Sdk"
    return home / "Android" / "Sdk"


def find_sdk(
    environ: Mapping[str, str] | None = None, system: str | None = None, home: Path | None = None
) -> SdkLocation | None:
    """ANDROID_HOME, then ANDROID_SDK_ROOT, then the OS default. PATH is never used."""
    env = os.environ if environ is None else environ
    for name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = env.get(name)
        if value and Path(value).is_dir():
            return SdkLocation(Path(value), name)
    default = default_sdk_path(system, home)
    if default.is_dir():
        return SdkLocation(default, "default")
    return None


def _exe(name: str, system: str | None = None) -> str:
    system = system or platform.system()
    if system == "Windows":
        return name + (".bat" if name in ("avdmanager", "sdkmanager") else ".exe")
    return name


def sdk_tool(sdk: Path, tool: str, system: str | None = None) -> Path | None:
    exe = _exe(tool, system)
    candidates: list[Path] = []
    if tool == "adb":
        candidates.append(sdk / "platform-tools" / exe)
    elif tool == "emulator":
        candidates.append(sdk / "emulator" / exe)
    elif tool in ("avdmanager", "sdkmanager"):
        candidates.append(sdk / "cmdline-tools" / "latest" / "bin" / exe)
        cmdline = sdk / "cmdline-tools"
        if cmdline.is_dir():
            candidates.extend(sorted(cmdline.glob(f"*/bin/{exe}"), reverse=True))
        candidates.append(sdk / "tools" / "bin" / exe)
    elif tool == "aapt2":
        bt = sdk / "build-tools"
        if bt.is_dir():
            candidates.extend(sorted(bt.glob(f"*/{exe}"), reverse=True))
    for c in candidates:
        if c.exists():
            return c
    return None


def require_tool(tool: str, sdk: SdkLocation | None = None) -> str:
    loc = sdk or find_sdk()
    if loc is None:
        raise ToolMissing(f"{tool} (Android SDK not found: set ANDROID_HOME)")
    path = sdk_tool(loc.path, tool)
    if path is None:
        raise ToolMissing(f"{tool} (not found in the Android SDK)")
    return str(path)


def parse_devices(output: str) -> list[tuple[str, str]]:
    """Parse ``adb devices`` output into (serial, state) pairs."""
    devices: list[tuple[str, str]] = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith(("List of devices", "*", "adb server")):
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))
    return devices


def parse_avd_list(output: str) -> list[str]:
    """Parse ``emulator -list-avds``, ignoring INFO/WARNING noise."""
    names: list[str] = []
    for line in output.splitlines():
        s = line.strip()
        if not s or s.startswith(("INFO", "WARNING", "ERROR", "Warning:", "|")) or " " in s:
            continue
        names.append(s)
    return names


class AdbClient:
    """adb bound to one serial (or none, for server-wide commands)."""

    def __init__(
        self,
        serial: str | None = None,
        *,
        adb_path: str | None = None,
        run_fn: RunFn | None = None,
        bytes_fn: BytesFn | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.serial = serial
        self._adb = adb_path
        self._run: RunFn = run_fn or proc.run
        self._bytes: BytesFn = bytes_fn or proc.run_bytes
        self._sleep = sleep
        self._clock = clock

    def for_serial(self, serial: str) -> AdbClient:
        """A client for another serial that shares this one's adb path and runners."""
        return AdbClient(
            serial,
            adb_path=self._adb,
            run_fn=self._run,
            bytes_fn=self._bytes,
            sleep=self._sleep,
            clock=self._clock,
        )

    @property
    def adb(self) -> str:
        if self._adb is None:
            self._adb = require_tool("adb")
        return self._adb

    def _base(self) -> list[str]:
        base = [self.adb]
        if self.serial:
            base += ["-s", self.serial]
        return base

    def cmd(self, *args: str, timeout_s: float = 30.0) -> ProcResult:
        return self._run([*self._base(), *args], timeout_s=timeout_s)

    def devices(self) -> list[tuple[str, str]]:
        res = self._run([self.adb, "devices"], timeout_s=20.0)
        return parse_devices(res.stdout)

    def shell(self, *args: str, timeout_s: float = 30.0) -> ProcResult:
        return self._run([*self._base(), "shell", *args], timeout_s=timeout_s)

    def exec_out(self, *args: str, timeout_s: float = 30.0) -> bytes:
        res = self._bytes([*self._base(), "exec-out", *args], timeout_s=timeout_s)
        if not res.ok:
            raise ProcError(f"adb exec-out {' '.join(args)} failed ({res.code}): {res.stderr.strip()}")
        return res.data

    def install(self, apk: str | os.PathLike[str], timeout_s: float = 300.0) -> ProcResult:
        return self._run([*self._base(), "install", "-r", "-t", os.fspath(apk)], timeout_s=timeout_s)

    def uninstall(self, package: str, timeout_s: float = 60.0) -> ProcResult:
        return self._run([*self._base(), "uninstall", package], timeout_s=timeout_s)

    def emu(self, *args: str, timeout_s: float = 20.0) -> ProcResult:
        return self._run([*self._base(), "emu", *args], timeout_s=timeout_s)

    def getprop(self, name: str) -> str:
        return self.shell("getprop", name, timeout_s=15.0).stdout.strip()

    def avd_name(self) -> str | None:
        """AVD name of an emulator serial (``adb emu avd name``); None for real devices."""
        if not (self.serial or "").startswith("emulator-"):
            return None
        try:
            res = self.emu("avd", "name", timeout_s=10.0)
        except ProcError:
            return None
        for line in res.stdout.splitlines():
            s = line.strip()
            if s and s != "OK":
                return s
        return None

    def wait_for_boot(self, timeout_s: float = 240.0, poll_s: float = 2.0) -> bool:
        """Poll ``getprop sys.boot_completed`` until it is 1 or the timeout passes."""
        deadline = self._clock() + timeout_s
        while True:
            try:
                if self.getprop("sys.boot_completed") == "1":
                    return True
            except ProcError:
                pass
            if self._clock() >= deadline:
                return False
            self._sleep(poll_s)


def run_tool(args: Sequence[str], timeout_s: float, run_fn: RunFn | None = None) -> ProcResult:
    return (run_fn or proc.run)(list(args), timeout_s=timeout_s)
