"""Doctor checks. Each returns ok/warn/fail/skip/info with a detail, a fix hint and the phase.

Only tool versions, counts and paths are reported; environment variable values
are never printed (an SDK found via ANDROID_HOME is reported by the variable name).
"""

from __future__ import annotations

import json
import platform
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from flutter_qa.devices.adb import SdkLocation, find_sdk, parse_avd_list, parse_devices, sdk_tool
from flutter_qa.util import proc
from flutter_qa.util.proc import ProcError, ProcResult

GB = 1024**3


class CheckStatus(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"
    INFO = "info"


@dataclass
class Check:
    id: str
    group: str
    status: CheckStatus
    detail: str
    fix: str = ""
    phase: int = 1
    required: bool = False


@dataclass
class DoctorEnv:
    """Everything the checks touch, injectable for tests."""

    run: Callable[..., ProcResult] = proc.run
    system: str = field(default_factory=platform.system)
    release: str = field(default_factory=platform.release)
    machine: str = field(default_factory=platform.machine)
    python_version: tuple[int, int, int] = field(default_factory=lambda: tuple(sys.version_info[:3]))  # type: ignore[assignment]
    which: Callable[[str], str | None] = shutil.which
    disk_free: Callable[[Path], int] = field(default_factory=lambda: lambda p: shutil.disk_usage(p).free)
    home: Path = field(default_factory=Path.home)
    sdk: Callable[[], SdkLocation | None] = find_sdk
    meminfo: Callable[[], str | None] = field(default_factory=lambda: _read_meminfo)


def _read_meminfo() -> str | None:
    p = Path("/proc/meminfo")
    return p.read_text() if p.is_file() else None


def _safe(env: DoctorEnv, args: list[str], timeout_s: float = 30.0) -> ProcResult | None:
    try:
        return env.run(args, timeout_s=timeout_s)
    except ProcError:
        return None


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _ram_bytes(env: DoctorEnv) -> int | None:
    if env.system == "Darwin":
        res = _safe(env, ["sysctl", "-n", "hw.memsize"], 10)
        if res and res.stdout.strip().isdigit():
            return int(res.stdout.strip())
        return None
    if env.system == "Linux":
        text = env.meminfo()
        m = re.search(r"MemTotal:\s+(\d+) kB", text or "")
        return int(m.group(1)) * 1024 if m else None
    if env.system == "Windows":  # pragma: no cover - exercised on Windows CI only
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))  # type: ignore[attr-defined]
            return int(stat.ullTotalPhys)
        except Exception:
            return None
    return None


def system_checks(env: DoctorEnv) -> list[Check]:
    out = [
        Check("system.os", "system", CheckStatus.OK, f"{env.system} {env.release}"),
        Check("system.arch", "system", CheckStatus.OK, env.machine),
    ]
    ram = _ram_bytes(env)
    if ram is None:
        out.append(Check("system.ram", "system", CheckStatus.WARN, "could not read installed RAM"))
    elif ram < 8 * GB:
        out.append(
            Check(
                "system.ram",
                "system",
                CheckStatus.WARN,
                f"{ram / GB:.0f} GB RAM",
                "8 GB+ recommended to run an emulator next to the IDE",
            )
        )
    else:
        out.append(Check("system.ram", "system", CheckStatus.OK, f"{ram / GB:.0f} GB RAM"))
    free = env.disk_free(env.home)
    free_gb = free / GB
    if free_gb < 15:
        status, fix = CheckStatus.FAIL, "free disk space: emulator images and runs need at least 15 GB"
    elif free_gb < 30:
        status, fix = CheckStatus.WARN, "less than 30 GB free; consider freeing space"
    else:
        status, fix = CheckStatus.OK, ""
    out.append(Check("system.disk", "system", status, f"{free_gb:.0f} GB free in home", fix, required=True))
    return out


def toolchain_checks(env: DoctorEnv) -> list[Check]:
    out: list[Check] = []
    v = env.python_version
    ok = v >= (3, 12, 0)
    out.append(
        Check(
            "toolchain.python",
            "toolchain",
            CheckStatus.OK if ok else CheckStatus.FAIL,
            f"Python {v[0]}.{v[1]}.{v[2]}",
            "" if ok else "use Python 3.12+ (uv python install 3.12)",
            required=True,
        )
    )
    flutter = env.which("flutter")
    if flutter is None:
        out.append(
            Check(
                "toolchain.flutter",
                "toolchain",
                CheckStatus.WARN,
                "flutter not on PATH",
                "needed only for source/hybrid mode and building the fixture app",
            )
        )
    else:
        res = _safe(env, [flutter, "--version", "--machine"], 120)
        info: dict[str, str] = {}
        if res and "{" in res.stdout:
            try:
                info = json.loads(res.stdout[res.stdout.index("{") : res.stdout.rindex("}") + 1])
            except ValueError:
                info = {}
        if info.get("frameworkVersion"):
            out.append(
                Check(
                    "toolchain.flutter",
                    "toolchain",
                    CheckStatus.OK,
                    f"Flutter {info['frameworkVersion']} (channel {info.get('channel', '?')})",
                )
            )
        else:
            out.append(
                Check(
                    "toolchain.flutter",
                    "toolchain",
                    CheckStatus.WARN,
                    "flutter --version failed",
                    "run 'flutter doctor'",
                )
            )
    dart = env.which("dart")
    res = _safe(env, [dart, "--version"], 60) if dart else None
    m = re.search(r"Dart SDK version:\s*(\S+)", res.output if res else "")
    if m:
        out.append(Check("toolchain.dart", "toolchain", CheckStatus.OK, f"Dart {m.group(1)}"))
    else:
        out.append(
            Check(
                "toolchain.dart",
                "toolchain",
                CheckStatus.WARN,
                "dart not found",
                "Dart ships with Flutter; add flutter/bin to PATH",
            )
        )
    return out


def _version_check(
    env: DoctorEnv,
    cid: str,
    tool: Path | None,
    args: list[str],
    name: str,
    required: bool,
    pattern: str,
    missing_fix: str,
) -> Check:
    status_missing = CheckStatus.FAIL if required else CheckStatus.WARN
    if tool is None:
        return Check(cid, "android", status_missing, f"{name} not found in the SDK", missing_fix, required=required)
    res = _safe(env, [str(tool), *args], 60)
    if res is None:
        return Check(cid, "android", status_missing, f"{name} did not run", missing_fix, required=required)
    lines = [ln for ln in res.output.splitlines() if not ln.startswith(("Warning:", "INFO", "WARNING"))]
    m = re.search(pattern, "\n".join(lines))
    version = m.group(1) if m else _first_line("\n".join(lines))[:60]
    return Check(cid, "android", CheckStatus.OK, f"{name} {version}", required=required)


def android_checks(env: DoctorEnv) -> tuple[list[Check], list[str]]:
    """Returns checks and the serials of running emulators (for the conflict check)."""
    sdk = env.sdk()
    if sdk is None:
        fix = "install Android Studio / cmdline-tools and set ANDROID_HOME"
        return [
            Check("android.sdk", "android", CheckStatus.FAIL, "Android SDK not found", fix, required=True),
            Check("android.adb", "android", CheckStatus.FAIL, "adb not found (no SDK)", fix, required=True),
            Check(
                "android.emulator",
                "android",
                CheckStatus.FAIL,
                "emulator not found (no SDK)",
                fix,
                required=True,
            ),
        ], []
    where = "found via $" + sdk.source + " (value not printed)" if sdk.source != "default" else f"found at {sdk.path}"
    out = [Check("android.sdk", "android", CheckStatus.OK, f"Android SDK {where}", required=True)]
    adb = sdk_tool(sdk.path, "adb", env.system)
    emulator = sdk_tool(sdk.path, "emulator", env.system)
    out.append(
        _version_check(
            env,
            "android.adb",
            adb,
            ["version"],
            "adb",
            True,
            r"Version (\S+)",
            "sdkmanager 'platform-tools'",
        )
    )
    out.append(
        _version_check(
            env,
            "android.emulator",
            emulator,
            ["-version"],
            "emulator",
            True,
            r"emulator version (\S+)",
            "sdkmanager 'emulator'",
        )
    )
    avdmanager = sdk_tool(sdk.path, "avdmanager", env.system)
    if avdmanager is None:
        out.append(
            Check(
                "android.avdmanager",
                "android",
                CheckStatus.WARN,
                "avdmanager not found in the SDK",
                "sdkmanager 'cmdline-tools;latest'",
            )
        )
    else:
        props = avdmanager.parent.parent / "source.properties"
        text = props.read_text(encoding="utf-8", errors="replace") if props.is_file() else ""
        m = re.search(r"Pkg\.Revision=(\S+)", text)
        rev = f"cmdline-tools {m.group(1)}" if m else "present"
        out.append(Check("android.avdmanager", "android", CheckStatus.OK, f"avdmanager ({rev})"))
    out.append(
        _version_check(
            env,
            "android.sdkmanager",
            sdk_tool(sdk.path, "sdkmanager", env.system),
            ["--version"],
            "sdkmanager",
            False,
            r"(?m)^(\d[\d.]*)\s*$",
            "sdkmanager 'cmdline-tools;latest'",
        )
    )
    running: list[str] = []
    if emulator is not None:
        res = _safe(env, [str(emulator), "-list-avds"], 30)
        avds = parse_avd_list(res.stdout) if res else []
        if not avds:
            out.append(
                Check(
                    "android.avds",
                    "android",
                    CheckStatus.WARN,
                    "no AVDs",
                    "create qa_small (360x640 dp) - see docs/android-emulator.md",
                )
            )
        elif "qa_small" not in avds:
            out.append(
                Check(
                    "android.avds",
                    "android",
                    CheckStatus.WARN,
                    f"AVDs: {', '.join(avds)} (no qa_small)",
                    "create the qa_small test AVD - see docs/android-emulator.md",
                )
            )
        else:
            out.append(Check("android.avds", "android", CheckStatus.OK, f"AVDs: {', '.join(avds)}"))
        res = _safe(env, [str(emulator), "-accel-check"], 60)
        text = res.output if res else ""
        meaningful = [ln.strip() for ln in text.splitlines() if ln.strip() and ln.strip() not in ("accel", "accel:")]
        accel_line = next(
            (ln for ln in meaningful if re.search(r"Hypervisor|KVM|WHPX|AEHD|HAXM|usable|installed", ln)),
            " ".join(meaningful)[:120],
        )
        if res is not None and res.code == 0:
            out.append(Check("android.accel", "android", CheckStatus.OK, accel_line or "acceleration available"))
        else:
            out.append(
                Check(
                    "android.accel",
                    "android",
                    CheckStatus.WARN,
                    accel_line or "accel-check failed",
                    "enable HVF (macOS) / WHPX or AEHD (Windows) / KVM (Linux)",
                )
            )
    if adb is not None:
        res = _safe(env, [str(adb), "devices"], 20)
        devices = parse_devices(res.stdout) if res else []
        running = [s for s, st in devices if s.startswith("emulator-") and st == "device"]
        listed = ", ".join(f"{s} ({st})" for s, st in devices) or "none"
        out.append(Check("android.devices", "android", CheckStatus.INFO, f"adb devices: {listed}"))
    return out, running


def java_check(env: DoctorEnv) -> Check:
    java = env.which("java")
    res = _safe(env, [java, "-version"], 30) if java else None
    m = re.search(r'version "(\d+)(?:\.(\d+))?', res.output if res else "")
    if not m:
        return Check("java", "java", CheckStatus.WARN, "java not found", "install JDK 17 and set JAVA_HOME")
    major = int(m.group(1))
    if major == 1 and m.group(2):
        major = int(m.group(2))
    if major < 17:
        return Check("java", "java", CheckStatus.FAIL, f"Java {major}", "JDK 17+ is required by the Android tools")
    return Check("java", "java", CheckStatus.OK, f"Java {major}")


def maestro_check(env: DoctorEnv) -> Check:
    maestro = env.which("maestro") or (
        str(env.home / ".maestro/bin/maestro") if (env.home / ".maestro/bin/maestro").exists() else None
    )
    res = _safe(env, [maestro, "--version"], 60) if maestro else None
    if res is None or not res.ok:
        return Check(
            "maestro",
            "maestro",
            CheckStatus.WARN,
            "maestro not found (Phase 2)",
            "curl -Ls https://get.maestro.mobile.dev | bash",
            phase=2,
        )
    return Check(
        "maestro",
        "maestro",
        CheckStatus.WARN,
        f"maestro {_first_line(res.stdout)} (used from Phase 2)",
        "",
        phase=2,
    )


def ios_checks(env: DoctorEnv) -> tuple[list[Check], int]:
    """Report-only iOS tooling. Returns checks and the number of booted simulators."""
    if env.system == "Windows":
        return [Check("ios", "ios", CheckStatus.INFO, "iOS unsupported on Windows", phase=2)], 0
    if env.system != "Darwin":
        return [Check("ios", "ios", CheckStatus.SKIP, f"iOS tools need macOS (this is {env.system})", phase=2)], 0
    out: list[Check] = []
    res = _safe(env, ["xcodebuild", "-version"], 60)
    if res and res.ok:
        out.append(Check("ios.xcodebuild", "ios", CheckStatus.OK, " ".join(res.stdout.split()), phase=2))
    else:
        out.append(
            Check(
                "ios.xcodebuild",
                "ios",
                CheckStatus.WARN,
                "xcodebuild not available",
                "install Xcode and run xcode-select -s",
                phase=2,
            )
        )
    booted = 0
    res = _safe(env, ["xcrun", "simctl", "list", "devices", "-j"], 60)
    try:
        devices = json.loads(res.stdout).get("devices", {}) if res and res.ok else None
    except ValueError:
        devices = None
    if devices is None:
        out.append(Check("ios.simctl", "ios", CheckStatus.WARN, "simctl not available", phase=2))
    else:
        sims = [d for runtime in devices.values() for d in runtime if d.get("isAvailable", True)]
        booted = sum(1 for d in sims if d.get("state") == "Booted")
        out.append(Check("ios.simctl", "ios", CheckStatus.OK, f"{len(sims)} simulators, {booted} booted", phase=2))
    pod = env.which("pod")
    res = _safe(env, [pod, "--version"], 60) if pod else None
    out.append(
        Check(
            "ios.pod",
            "ios",
            CheckStatus.OK if res and res.ok else CheckStatus.WARN,
            f"CocoaPods {_first_line(res.stdout)}" if res and res.ok else "CocoaPods not found",
            "" if res and res.ok else "brew install cocoapods",
            phase=2,
        )
    )
    res = _safe(env, ["xcrun", "devicectl", "--version"], 60)
    out.append(
        Check(
            "ios.devicectl",
            "ios",
            CheckStatus.OK if res and res.ok else CheckStatus.WARN,
            f"devicectl {_first_line(res.output)}" if res and res.ok else "devicectl not available",
            phase=2,
        )
    )
    return out, booted


def run_all(env: DoctorEnv | None = None) -> list[Check]:
    env = env or DoctorEnv()
    checks = system_checks(env) + toolchain_checks(env)
    android, running = android_checks(env)
    checks += android
    checks.append(java_check(env))
    checks.append(maestro_check(env))
    ios, booted = ios_checks(env)
    checks += ios
    if running and booted:
        checks.append(
            Check(
                "conflict.emulator_and_sim",
                "system",
                CheckStatus.WARN,
                f"{len(running)} Android emulator(s) and {booted} iOS simulator(s) are running at the same time",
                "expect high RAM/CPU use; flutter-qa never stops either one for you",
            )
        )
    return checks


def exit_code(checks: list[Check]) -> int:
    """0 only if every required (Android Phase 1) check passed."""
    return 0 if all(c.status in (CheckStatus.OK, CheckStatus.WARN) for c in checks if c.required) else 1
