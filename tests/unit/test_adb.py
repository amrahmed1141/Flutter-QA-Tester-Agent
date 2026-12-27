from pathlib import Path

import pytest

from flutter_qa.devices.adb import (
    AdbClient,
    default_sdk_path,
    find_sdk,
    parse_avd_list,
    parse_devices,
    require_tool,
    sdk_tool,
)
from flutter_qa.util.proc import BytesResult, ProcError, ToolMissing


def test_sdk_lookup_order(tmp_path: Path) -> None:
    home_sdk = tmp_path / "home" / "Library/Android/sdk"
    home_sdk.mkdir(parents=True)
    a = tmp_path / "a"
    a.mkdir()
    b = tmp_path / "b"
    b.mkdir()
    env = {"ANDROID_HOME": str(a), "ANDROID_SDK_ROOT": str(b), "PATH": "/usr/bin"}
    assert find_sdk(env, "Darwin", tmp_path / "home") == find_sdk(env, "Darwin", tmp_path / "home")
    assert find_sdk(env, "Darwin", tmp_path / "home").source == "ANDROID_HOME"  # type: ignore[union-attr]
    loc = find_sdk({"ANDROID_SDK_ROOT": str(b)}, "Darwin", tmp_path / "home")
    assert loc is not None and loc.source == "ANDROID_SDK_ROOT" and loc.path == b
    loc = find_sdk({"ANDROID_HOME": str(tmp_path / "missing")}, "Darwin", tmp_path / "home")
    assert loc is not None and loc.source == "default" and loc.path == home_sdk
    assert find_sdk({}, "Linux", tmp_path / "nohome") is None


def test_default_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert default_sdk_path("Darwin", tmp_path) == tmp_path / "Library/Android/sdk"
    assert default_sdk_path("Linux", tmp_path) == tmp_path / "Android/Sdk"
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert default_sdk_path("Windows", tmp_path) == tmp_path / "local/Android/Sdk"
    monkeypatch.delenv("LOCALAPPDATA")
    assert default_sdk_path("Windows", tmp_path) == tmp_path / "AppData/Local/Android/Sdk"


def test_sdk_tool_never_uses_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert sdk_tool(tmp_path, "adb", "Darwin") is None
    (tmp_path / "platform-tools").mkdir()
    (tmp_path / "platform-tools/adb.exe").write_text("")
    assert sdk_tool(tmp_path, "adb", "Windows") == tmp_path / "platform-tools/adb.exe"
    (tmp_path / "cmdline-tools/19.0/bin").mkdir(parents=True)
    (tmp_path / "cmdline-tools/19.0/bin/avdmanager").write_text("")
    assert sdk_tool(tmp_path, "avdmanager", "Linux") == tmp_path / "cmdline-tools/19.0/bin/avdmanager"
    (tmp_path / "build-tools/36.0.0").mkdir(parents=True)
    (tmp_path / "build-tools/36.0.0/aapt2").write_text("")
    assert sdk_tool(tmp_path, "aapt2", "Linux") == tmp_path / "build-tools/36.0.0/aapt2"
    assert sdk_tool(tmp_path, "unknown", "Linux") is None
    monkeypatch.setattr("flutter_qa.devices.adb.find_sdk", lambda: None)
    with pytest.raises(ToolMissing, match="ANDROID_HOME"):
        require_tool("adb")


def test_parsers() -> None:
    out = "* daemon started\nList of devices attached\nemulator-5554\tdevice\nR58\tunauthorized\n\n"
    assert parse_devices(out) == [("emulator-5554", "device"), ("R58", "unauthorized")]
    avds = "INFO    | Storing crashdata in: /tmp\nWarning: SDK XML version 4\nPixel_9\nqa_small\n"
    assert parse_avd_list(avds) == ["Pixel_9", "qa_small"]


def test_exec_out_and_errors() -> None:
    def good(args: list[str], *, timeout_s: float) -> BytesResult:
        return BytesResult(args, 0, b"data", "", 0.0)

    def bad(args: list[str], *, timeout_s: float) -> BytesResult:
        return BytesResult(args, 1, b"", "device offline", 0.0)

    assert AdbClient("s", adb_path="/adb", bytes_fn=good).exec_out("cat", "x") == b"data"  # type: ignore[arg-type]
    with pytest.raises(ProcError, match="device offline"):
        AdbClient("s", adb_path="/adb", bytes_fn=bad).exec_out("cat", "x")  # type: ignore[arg-type]


def test_wait_for_boot_times_out() -> None:
    from flutter_qa.util.proc import ProcResult

    t = {"now": 0.0}

    def run(args: list[str], *, timeout_s: float) -> ProcResult:
        if t["now"] < 4:
            raise ProcError("device offline")
        return ProcResult(args, 0, "0\n", "", 0.0)

    def sleep(s: float) -> None:
        t["now"] += s

    adb = AdbClient("emulator-5554", adb_path="/adb", run_fn=run, sleep=sleep, clock=lambda: t["now"])  # type: ignore[arg-type]
    assert adb.wait_for_boot(timeout_s=10, poll_s=2) is False
    assert t["now"] >= 10

    def broken(args: list[str], *, timeout_s: float) -> ProcResult:
        raise ProcError("x")

    assert AdbClient("emulator-5554", adb_path="/adb", run_fn=broken).avd_name() is None  # type: ignore[arg-type]
