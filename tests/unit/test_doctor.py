import json
from pathlib import Path

import pytest
from rich.console import Console

from flutter_qa.devices.adb import SdkLocation
from flutter_qa.doctor.checks import CheckStatus, DoctorEnv, exit_code, run_all
from flutter_qa.doctor.report import render, to_json
from flutter_qa.util.proc import ToolMissing
from tests.unit.fakes import FakeRun, ok

GB = 1024**3

SIMCTL = json.dumps(
    {
        "devices": {
            "iOS-26-2": [
                {"name": "iPhone 14 Pro Max", "state": "Booted", "isAvailable": True},
                {"name": "QA iPhone SE", "state": "Shutdown", "isAvailable": True},
            ]
        }
    }
)


def make_sdk(root: Path, *, adb: bool = True, emulator: bool = True) -> SdkLocation:
    if adb:
        (root / "platform-tools").mkdir(parents=True)
        (root / "platform-tools/adb").write_text("")
    if emulator:
        (root / "emulator").mkdir(parents=True)
        (root / "emulator/emulator").write_text("")
    bin_dir = root / "cmdline-tools/latest/bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "avdmanager").write_text("")
    (bin_dir / "sdkmanager").write_text("")
    (root / "cmdline-tools/latest/source.properties").write_text("Pkg.Revision=20.0\n")
    return SdkLocation(root, "ANDROID_HOME")


def mac_rules(devices: str = "List of devices attached\n") -> dict[str, object]:
    return {
        "sysctl": ok("17179869184\n"),
        "flutter --version --machine": ok('Update available!\n{"frameworkVersion": "3.41.2", "channel": "stable"}'),
        "dart --version": ok("Dart SDK version: 3.11.0 (stable)"),
        "adb version": ok("Android Debug Bridge version 1.0.41\nVersion 36.0.2-14143358\n"),
        "emulator -version": ok("Android emulator version 36.5.2.0 (build_id 1) (CL:N/A)\n"),
        "sdkmanager --version": ok("Warning: SDK XML version 4\n20.0\n"),
        "-list-avds": ok("INFO    | Storing crashdata\nPixel_9\nflutter_emulator\nqa_small\n"),
        "-accel-check": ok("accel:\n0\nHypervisor.Framework OS X Version 26.6\naccel\n"),
        "adb devices": ok(devices),
        "java -version": ok("", 'openjdk version "17.0.12" 2024-07-16'),
        "maestro --version": ok("2.14.0\n"),
        "xcodebuild -version": ok("Xcode 26.2\nBuild version 17C52\n"),
        "simctl list devices -j": ok(SIMCTL),
        "pod --version": ok("1.16.2\n"),
        "devicectl --version": ok("506.6\n"),
    }


def env_for(
    tmp_path: Path,
    rules: dict[str, object],
    sdk: SdkLocation | None,
    *,
    system: str = "Darwin",
    free_gb: float = 110,
    py: tuple[int, int, int] = (3, 12, 16),
) -> DoctorEnv:
    tools = {
        "flutter": "/fvm/bin/flutter",
        "dart": "/fvm/bin/dart",
        "java": "/jdk/bin/java",
        "maestro": "/m/bin/maestro",
        "pod": "/usr/local/bin/pod",
    }
    return DoctorEnv(
        run=FakeRun(rules),  # type: ignore[arg-type]
        system=system,
        release="25.6.0",
        machine="x86_64",
        python_version=py,
        which=tools.get,
        disk_free=lambda p: int(free_gb * GB),
        home=tmp_path,
        sdk=lambda: sdk,
        meminfo=lambda: "MemTotal:       16384000 kB\n",
    )


def by_id(checks: list) -> dict:  # type: ignore[type-arg]
    return {c.id: c for c in checks}


def test_all_ok_on_mac(tmp_path: Path) -> None:
    checks = run_all(env_for(tmp_path, mac_rules(), make_sdk(tmp_path / "sdk")))
    c = by_id(checks)
    assert exit_code(checks) == 0
    assert c["system.ram"].detail == "16 GB RAM"
    assert c["toolchain.flutter"].detail == "Flutter 3.41.2 (channel stable)"
    assert c["toolchain.dart"].detail == "Dart 3.11.0"
    assert c["android.adb"].detail == "adb 36.0.2-14143358"
    assert c["android.emulator"].detail == "emulator 36.5.2.0"
    assert c["android.sdkmanager"].detail == "sdkmanager 20.0"
    assert c["android.avdmanager"].detail == "avdmanager (cmdline-tools 20.0)"
    assert c["android.avds"].detail == "AVDs: Pixel_9, flutter_emulator, qa_small"
    assert c["android.accel"].detail == "Hypervisor.Framework OS X Version 26.6"
    assert c["java"].detail == "Java 17"
    assert c["maestro"].status == CheckStatus.WARN and c["maestro"].phase == 2
    assert c["ios.simctl"].detail == "2 simulators, 1 booted"
    assert "conflict.emulator_and_sim" not in c
    assert "value not printed" in c["android.sdk"].detail and str(tmp_path) not in c["android.sdk"].detail


def test_conflict_warning_kills_nothing(tmp_path: Path) -> None:
    rules = mac_rules("List of devices attached\nemulator-5554\tdevice\n")
    env = env_for(tmp_path, rules, make_sdk(tmp_path / "sdk"))
    checks = run_all(env)
    conflict = by_id(checks)["conflict.emulator_and_sim"]
    assert conflict.status == CheckStatus.WARN and "never stops" in conflict.fix
    calls = env.run.calls  # type: ignore[attr-defined]
    assert calls and all("kill" not in c and "shutdown" not in c and "emu" not in c for c in calls)
    assert exit_code(checks) == 0


def test_missing_adb_and_emulator_fail(tmp_path: Path) -> None:
    checks = run_all(env_for(tmp_path, mac_rules(), make_sdk(tmp_path / "sdk", adb=False, emulator=False)))
    c = by_id(checks)
    assert c["android.adb"].status == CheckStatus.FAIL and c["android.emulator"].status == CheckStatus.FAIL
    assert exit_code(checks) == 1


def test_no_sdk_fails(tmp_path: Path) -> None:
    checks = run_all(env_for(tmp_path, {}, None, system="Linux"))
    c = by_id(checks)
    assert c["android.sdk"].status == CheckStatus.FAIL and exit_code(checks) == 1
    assert c["ios"].status == CheckStatus.SKIP and c["system.ram"].detail == "16 GB RAM"
    assert c["toolchain.flutter"].status == CheckStatus.WARN  # flutter --version gave no JSON
    assert c["java"].status == CheckStatus.WARN and c["maestro"].status == CheckStatus.WARN


def test_windows_ios_is_info(tmp_path: Path) -> None:
    checks = run_all(env_for(tmp_path, mac_rules(), make_sdk(tmp_path / "sdk"), system="Windows"))
    assert by_id(checks)["ios"].status == CheckStatus.INFO
    assert by_id(checks)["ios"].detail == "iOS unsupported on Windows"


@pytest.mark.parametrize(
    ("free", "status", "code"), [(10, CheckStatus.FAIL, 1), (20, CheckStatus.WARN, 0), (50, CheckStatus.OK, 0)]
)
def test_disk_thresholds(tmp_path: Path, free: float, status: CheckStatus, code: int) -> None:
    checks = run_all(env_for(tmp_path, mac_rules(), make_sdk(tmp_path / "sdk"), free_gb=free))
    assert by_id(checks)["system.disk"].status == status and exit_code(checks) == code


def test_old_python_and_java_and_missing_qa_small(tmp_path: Path) -> None:
    rules = mac_rules()
    rules["java -version"] = ok("", 'java version "1.8.0_301"')
    rules["-list-avds"] = ok("Pixel_9\n")
    rules["-accel-check"] = ok("", "HVF is not available", code=1)
    rules["sysctl"] = ok("4294967296\n")
    checks = run_all(env_for(tmp_path, rules, make_sdk(tmp_path / "sdk"), py=(3, 11, 2)))
    c = by_id(checks)
    assert c["toolchain.python"].status == CheckStatus.FAIL and exit_code(checks) == 1
    assert c["java"].status == CheckStatus.FAIL and c["java"].detail == "Java 8"
    assert c["android.avds"].status == CheckStatus.WARN and "no qa_small" in c["android.avds"].detail
    assert c["android.accel"].status == CheckStatus.WARN
    assert c["system.ram"].status == CheckStatus.WARN


def test_tools_raising_are_handled(tmp_path: Path) -> None:
    rules = {k: ToolMissing(k) for k in mac_rules()}
    checks = run_all(env_for(tmp_path, rules, make_sdk(tmp_path / "sdk")))  # type: ignore[arg-type]
    c = by_id(checks)
    assert c["android.adb"].status == CheckStatus.FAIL and c["android.avds"].status == CheckStatus.WARN
    assert c["ios.xcodebuild"].status == CheckStatus.WARN and c["ios.simctl"].status == CheckStatus.WARN
    assert c["system.ram"].status == CheckStatus.WARN


def test_doctor_never_prints_env_values(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret_sdk = tmp_path / "sdk-SECRET-PATH-123"
    monkeypatch.setenv("ANDROID_HOME", str(secret_sdk))
    monkeypatch.setenv("QA_TOKEN", "tok-should-never-appear")
    checks = run_all(env_for(tmp_path, mac_rules(), make_sdk(secret_sdk)))
    text = to_json(checks)
    console = Console(record=True, width=200)
    render(checks, console)
    rendered = console.export_text()
    for out in (text, rendered):
        assert "SECRET-PATH-123" not in out and "tok-should-never-appear" not in out
    assert json.loads(text)["ok"] is True
    assert "requirements met" in rendered
