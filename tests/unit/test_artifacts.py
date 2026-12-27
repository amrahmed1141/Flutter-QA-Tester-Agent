from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from flutter_qa.run.artifacts import (
    ArtifactStore,
    SelfBootRegistry,
    clean_runs,
    latest_run_dir,
    make_run_id,
    parse_duration,
    run_started_at,
    slug,
)
from flutter_qa.util import redact


def test_run_id_and_slug() -> None:
    now = datetime(2026, 12, 27, 9, 30, 5, tzinfo=UTC)
    assert make_run_id("BH Store!", now) == "20261227-093005-bh-store"
    assert slug("***") == "app"
    assert run_started_at("20261227-093005-bh-store") == now
    assert run_started_at("not-a-run") is None


def test_store_writes_and_redacts(tmp_path: Path) -> None:
    redact.register("secret-value-1")
    store = ArtifactStore(tmp_path / "run")
    assert store.save_screenshot(b"png1") == "screens/001.png"
    assert store.save_screenshot(b"png2") == "screens/002.png"
    assert store.save_hierarchy("<hierarchy/>") == "hierarchy/001.xml"
    assert store.save_log("token secret-value-1") == "logs/logcat.txt"
    store.append_step({"case": {"actual": "secret-value-1"}})
    store.append_step({"n": 2})
    store.write_json("run.json", {"a": ["secret-value-1"]})
    store.write_text("report.md", "# secret-value-1")
    assert "secret-value-1" not in (tmp_path / "run/logs/logcat.txt").read_text()
    assert len((tmp_path / "run/steps.jsonl").read_text().splitlines()) == 2
    for name in ("steps.jsonl", "run.json", "report.md"):
        assert "secret-value-1" not in (tmp_path / "run" / name).read_text()
    assert store.list_artifacts() == [
        "hierarchy/001.xml",
        "logs/logcat.txt",
        "report.md",
        "run.json",
        "screens/001.png",
        "screens/002.png",
        "steps.jsonl",
    ]
    with pytest.raises(FileExistsError):
        ArtifactStore(tmp_path / "run")


def test_registry(tmp_path: Path) -> None:
    reg = SelfBootRegistry(tmp_path)
    assert reg.entries() == [] and reg.get("emulator-5554") is None
    reg.add("emulator-5554", "qa_small", 123)
    reg.add("emulator-5554", "qa_small", 124)
    assert reg.get("emulator-5554") is not None and reg.get("emulator-5554")["pid"] == 124  # type: ignore[index]
    assert len(reg.entries()) == 1
    reg.remove("emulator-5554")
    assert reg.entries() == []
    reg.path.write_text("{not json")
    assert reg.entries() == []


def make_run(root: Path, name: str, with_json: bool = True) -> Path:
    p = root / name
    p.mkdir(parents=True)
    if with_json:
        (p / "run.json").write_text("{}")
    return p


def test_latest_run_dir(tmp_path: Path) -> None:
    assert latest_run_dir(tmp_path / "missing") is None
    make_run(tmp_path, "20261220-000000-a")
    newest = make_run(tmp_path, "20261227-000000-a")
    make_run(tmp_path, "20261229-000000-a", with_json=False)
    assert latest_run_dir(tmp_path) == newest


def test_clean_only_deletes_old_run_dirs(tmp_path: Path) -> None:
    now = datetime(2026, 12, 27, tzinfo=UTC)
    old = make_run(tmp_path, "20261201-000000-app")
    recent = make_run(tmp_path, "20261226-000000-app")
    no_json = make_run(tmp_path, "20261101-000000-app", with_json=False)
    other = make_run(tmp_path, "my-notes")
    (tmp_path / "20261101-000000-file").write_text("not a dir")
    (tmp_path / ".self-booted.json").write_text("{}")
    outside = make_run(tmp_path.parent / f"{tmp_path.name}-outside", "20261101-000000-x")
    link = tmp_path / "20261102-000000-link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:  # Windows without symlink privilege
        link = outside

    assert clean_runs(tmp_path, timedelta(days=7), now=now, dry_run=True) == [old]
    assert old.exists()
    assert clean_runs(tmp_path, timedelta(days=7), now=now) == [old]
    assert not old.exists()
    for p in (recent, no_json, other, outside, link, tmp_path / ".self-booted.json"):
        assert p.exists()
    assert clean_runs(tmp_path / "missing", timedelta(days=1)) == []


def test_parse_duration() -> None:
    assert parse_duration("7d") == timedelta(days=7)
    assert parse_duration("12h") == timedelta(hours=12)
    assert parse_duration("30m") == timedelta(minutes=30)
    assert parse_duration("2w") == timedelta(weeks=2)
    assert parse_duration("45s") == timedelta(seconds=45)
    with pytest.raises(ValueError):
        parse_duration("seven days")
