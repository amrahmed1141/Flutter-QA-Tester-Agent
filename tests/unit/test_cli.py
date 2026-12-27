import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from flutter_qa import cli
from flutter_qa.doctor.checks import Check, CheckStatus
from flutter_qa.run.artifacts import SelfBootRegistry

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[2]


def test_version_and_help() -> None:
    assert "flutter-qa 0.1.0" in runner.invoke(cli.app, ["--version"]).output
    assert "doctor" in runner.invoke(cli.app, ["--help"]).output


def test_config_validate_and_schema(tmp_path: Path) -> None:
    res = runner.invoke(cli.app, ["config", "validate", str(ROOT / "examples/configs/apk-only.yaml")])
    assert res.exit_code == 0 and "valid" in res.output
    bad = tmp_path / "bad.yaml"
    bad.write_text("version: 1\napp: {name: a, android_package: com.a.b}\ninput: {mode: apk}\nai: {}\n")
    res = runner.invoke(cli.app, ["config", "validate", str(bad)])
    assert res.exit_code == 1
    res = runner.invoke(cli.app, ["config", "schema"])
    assert res.exit_code == 0 and json.loads(res.output)["title"] == "QAConfig"


def test_test_without_device_is_blocked_exit_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cli, "resolve_target", lambda spec, adb, reg: (None, "no Android device or emulator is connected")
    )
    monkeypatch.setattr(cli, "apk_package", lambda apk: None)
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"x")
    out = tmp_path / "runs"
    res = runner.invoke(
        cli.app, ["test", "--apk", str(apk), "--package", "dev.flutterqa.fixture", "--out-dir", str(out)]
    )
    assert res.exit_code == 2, res.output
    run = next(out.iterdir())
    data = json.loads((run / "report.json").read_text())
    assert data["verdict"] == "blocked" and {c["status"] for c in data["cases"]} == {"blocked"}
    assert (run / "report.md").is_file()
    res = runner.invoke(cli.app, ["report", "--latest", "--out-dir", str(out)])
    assert res.exit_code == 0 and "BLOCKED" in res.output
    res = runner.invoke(cli.app, ["report", "--latest", "--json", "--out-dir", str(out)])
    body = res.output[: res.output.rindex("}") + 1]
    assert res.exit_code == 0 and json.loads(body)["verdict"] == "blocked"


def test_config_steps_become_actions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "resolve_target", lambda spec, adb, reg: (None, "no device"))
    monkeypatch.setattr(cli, "apk_package", lambda apk: None)
    (tmp_path / "app.apk").write_bytes(b"x")
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        "version: 1\napp: {name: fixture, android_package: dev.flutterqa.fixture}\ninput: {mode: apk, apk: app.apk}\n"
        "steps:\n  - long-press: appbar_title\n"
    )
    out = tmp_path / "runs"
    res = runner.invoke(cli.app, ["test", "--config", str(cfg), "--action", "tap:item_1", "--out-dir", str(out)])
    assert res.exit_code == 2, res.output
    run = json.loads((next(out.iterdir()) / "run.json").read_text())
    assert run["actions"] == ["long-press:appbar_title", "tap:item_1"]
    report = json.loads((next(out.iterdir()) / "report.json").read_text())
    ids = [c["id"] for c in report["cases"]]
    assert ids.index("SMK-A01") < ids.index("SMK-A02") < ids.index("SMK-09")


def test_test_usage_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert runner.invoke(cli.app, ["test"]).exit_code == 64
    cfg = ROOT / "examples/configs/apk-only.yaml"
    assert runner.invoke(cli.app, ["test", "--config", str(cfg), "--apk", "x.apk"]).exit_code == 64
    assert runner.invoke(cli.app, ["test", "--apk", "x.apk", "--package", "a.b", "--action", "swipe:x"]).exit_code == 64
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"x")
    monkeypatch.setattr(cli, "apk_package", lambda apk: "com.other.app")
    res = runner.invoke(
        cli.app, ["test", "--apk", str(apk), "--package", "dev.flutterqa.fixture", "--out-dir", str(tmp_path / "runs")]
    )
    assert res.exit_code == 64 and "refusing" in res.output
    assert not (tmp_path / "runs").exists()


def test_report_and_clean(tmp_path: Path) -> None:
    assert runner.invoke(cli.app, ["report", "--latest", "--out-dir", str(tmp_path)]).exit_code == 1
    assert runner.invoke(cli.app, ["report", "--out-dir", str(tmp_path)]).exit_code == 64
    old = tmp_path / "20200101-000000-app"
    old.mkdir()
    (old / "run.json").write_text("{}")
    keep = tmp_path / "keep-me"
    keep.mkdir()
    res = runner.invoke(cli.app, ["clean", "--older-than", "7d", "--dry-run", "--out-dir", str(tmp_path)])
    assert res.exit_code == 0 and "would delete 1" in res.output and old.exists()
    res = runner.invoke(cli.app, ["clean", "--older-than", "7d", "--out-dir", str(tmp_path)])
    assert res.exit_code == 0 and not old.exists() and keep.exists()
    assert runner.invoke(cli.app, ["clean", "--older-than", "soon", "--out-dir", str(tmp_path)]).exit_code == 64


def test_shutdown_requires_flag_and_registry(tmp_path: Path) -> None:
    assert runner.invoke(cli.app, ["device", "shutdown", "--out-dir", str(tmp_path)]).exit_code == 2
    res = runner.invoke(cli.app, ["device", "shutdown", "--self-booted", "--out-dir", str(tmp_path)])
    assert res.exit_code == 0 and "nothing to do" in res.output


def test_shutdown_refuses_unknown_serial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    SelfBootRegistry(tmp_path).add("emulator-5556", "qa_small", 1)
    res = runner.invoke(
        cli.app, ["device", "shutdown", "--self-booted", "--device", "emulator-5554", "--out-dir", str(tmp_path)]
    )
    assert res.exit_code == 1 and "refused" in res.output


def test_doctor_exit_codes(monkeypatch: pytest.MonkeyPatch) -> None:
    good = [Check("android.adb", "android", CheckStatus.OK, "adb 36", required=True)]
    bad = [Check("android.adb", "android", CheckStatus.FAIL, "adb missing", required=True)]
    monkeypatch.setattr(cli.doctor_checks, "run_all", lambda: good)
    assert runner.invoke(cli.app, ["doctor"]).exit_code == 0
    res = runner.invoke(cli.app, ["doctor", "--json"])
    assert res.exit_code == 0 and json.loads(res.output)["ok"] is True
    monkeypatch.setattr(cli.doctor_checks, "run_all", lambda: bad)
    assert runner.invoke(cli.app, ["doctor"]).exit_code == 1
