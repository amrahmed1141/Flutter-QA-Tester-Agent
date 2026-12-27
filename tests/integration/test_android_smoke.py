"""Device integration tests. Need a running emulator (qa_small) and the fixture APK.

    QA_TEST_SERIAL=emulator-5554 uv run pytest -m device

The fixture APK must be built with
    (cd examples/fixture_app && flutter build apk --debug --dart-define=flutter.inspector.structuredErrors=false)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from flutter_qa import cli
from flutter_qa.devices.adb import AdbClient
from flutter_qa.devices.android import AndroidController

ROOT = Path(__file__).resolve().parents[2]
PKG = "dev.flutterqa.fixture"
SERIAL = os.environ.get("QA_TEST_SERIAL", "")
APK = Path(os.environ.get("QA_TEST_APK", ROOT / "examples/fixture_app/build/app/outputs/flutter-apk/app-debug.apk"))

pytestmark = [
    pytest.mark.device,
    pytest.mark.skipif(not SERIAL, reason="set QA_TEST_SERIAL to a running emulator serial"),
    pytest.mark.skipif(not APK.is_file(), reason=f"fixture APK not built: {APK}"),
]
runner = CliRunner()


def run_test(tmp_path: Path, *extra: str, device: str | None = None) -> tuple[int, dict[str, Any], Path]:
    out = tmp_path / "runs"
    args = ["test", "--apk", str(APK), "--package", PKG, "--device", device or SERIAL, "--out-dir", str(out), *extra]
    res = runner.invoke(cli.app, args)
    run_dir = next(p for p in out.iterdir() if p.is_dir())
    report = json.loads((run_dir / "report.json").read_text())
    print(res.output)
    return res.exit_code, report, run_dir


def run_config(tmp_path: Path, name: str) -> tuple[int, dict[str, Any], Path]:
    out = tmp_path / "runs"
    cfg = ROOT / "examples" / "configs" / name
    res = runner.invoke(cli.app, ["test", "--config", str(cfg), "--device", SERIAL, "--out-dir", str(out)])
    run_dir = next(p for p in out.iterdir() if p.is_dir())
    print(res.output)
    return res.exit_code, json.loads((run_dir / "report.json").read_text()), run_dir


def cases(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in report["cases"]}


def test_smoke_all_passed_with_artifacts(tmp_path: Path) -> None:
    code, report, run_dir = run_test(tmp_path)
    assert code == 0 and report["verdict"] == "passed"
    assert all(c["status"] == "passed" and c["evidence"] for c in report["cases"])
    assert report["findings"] == []
    for name in ("run.json", "steps.jsonl", "screens/001.png", "hierarchy/001.xml", "logs/logcat.txt", "report.md"):
        assert (run_dir / name).is_file(), name
    assert (run_dir / "screens/001.png").read_bytes().startswith(b"\x89PNG")
    assert report["device"]["width_dp"] == 360.0


def test_crash_is_failed_critical(tmp_path: Path) -> None:
    code, report, _ = run_test(tmp_path, "--action", "long-press:appbar_title")
    assert code == 1 and report["verdict"] == "failed"
    assert cases(report)["SMK-09"]["status"] == "failed"
    crit = [f for f in report["findings"] if f["severity"] == "CRITICAL"]
    assert crit and crit[0]["category"] == "crash" and crit[0]["kind"] == "CONFIRMED_DEFECT"
    assert any("planted crash from the platform channel" in line for line in crit[0]["logs"])


def test_overflow_on_qa_small(tmp_path: Path) -> None:
    code, report, _ = run_test(tmp_path, "--action", "tap:open_overflow")
    assert report["device"]["width_dp"] < 400, "run this on qa_small (360 dp wide)"
    assert code == 1
    overflow = [f for f in report["findings"] if f["category"] == "layout-overflow"]
    assert len(overflow) == 1 and overflow[0]["severity"] == "MEDIUM"
    assert "A RenderFlex overflowed by 40 pixels on the right." in overflow[0]["actual"]


def test_reset_clears_app_data(tmp_path: Path) -> None:
    adb = AdbClient(SERIAL)
    AndroidController(adb, PKG).install(APK)
    adb.shell("run-as", PKG, "mkdir", "-p", "files")
    adb.shell("run-as", PKG, "touch", "files/flutter-qa-marker")
    assert "flutter-qa-marker" in adb.shell("run-as", PKG, "ls", "files").stdout
    code, report, _ = run_test(tmp_path, "--reset")
    assert code == 0 and cases(report)["SMK-02R"]["status"] == "passed"
    assert "flutter-qa-marker" not in adb.shell("run-as", PKG, "ls", "files").output


def test_no_device_is_blocked_exit_2(tmp_path: Path) -> None:
    code, report, _ = run_test(tmp_path, device="emulator-5998")
    assert code == 2 and report["verdict"] == "blocked"
    assert {c["status"] for c in report["cases"]} == {"blocked"}
    assert all(c["reason"] for c in report["cases"])


def test_seeded_crash_via_config_step(tmp_path: Path) -> None:
    code, report, run_dir = run_config(tmp_path, "seeded-crash.yaml")
    assert code == 1 and report["verdict"] == "failed"
    ids = [c["id"] for c in report["cases"]]
    assert ids.index("SMK-A01") < ids.index("SMK-09")
    assert cases(report)["SMK-A01"]["status"] == "passed" and cases(report)["SMK-09"]["status"] == "failed"
    crit = [f for f in report["findings"] if f["severity"] == "CRITICAL"]
    assert crit and crit[0]["category"] == "crash" and "long-press 'appbar_title'" in crit[0]["steps"]
    assert "long-press 'appbar_title'" in (run_dir / "report.md").read_text()


def test_seeded_unhandled_via_config_step(tmp_path: Path) -> None:
    code, report, _ = run_config(tmp_path, "seeded-unhandled.yaml")
    assert code == 1 and report["verdict"] == "failed"
    assert cases(report)["SMK-A01"]["status"] == "passed" and cases(report)["SMK-13"]["status"] == "failed"
    assert cases(report)["SMK-09"]["status"] == "passed", "the process stays alive"
    high = [f for f in report["findings"] if f["category"] == "dart-unhandled-exception"]
    assert len(high) == 1 and high[0]["severity"] == "HIGH" and "tap 'throw_unhandled'" in high[0]["steps"]
    assert "seeded unhandled exception" in high[0]["actual"]
