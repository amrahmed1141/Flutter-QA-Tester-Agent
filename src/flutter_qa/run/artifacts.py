"""Run directories, artifact files, the self-booted registry and run cleanup."""

from __future__ import annotations

import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from flutter_qa.util.redact import redact

RUN_DIR_RE = re.compile(r"^(\d{8}-\d{6})-[a-z0-9][a-z0-9_-]*$")
_DURATION_RE = re.compile(r"^(\d+)\s*([smhdw])$")


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_")
    return s or "app"


def make_run_id(app: str, now: datetime | None = None) -> str:
    now = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{now:%Y%m%d-%H%M%S}-{slug(app)}"


def run_started_at(name: str) -> datetime | None:
    m = RUN_DIR_RE.match(name)
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y%m%d-%H%M%S").replace(tzinfo=UTC)


def _redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: _redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_redact_obj(v) for v in obj]
    return obj


class ArtifactStore:
    """Writes everything for one run under its run dir. Text is redacted on the way out."""

    def __init__(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        self.run_dir.mkdir(parents=True, exist_ok=False)
        self._screens = 0
        self._trees = 0

    def rel(self, path: Path) -> str:
        return path.relative_to(self.run_dir).as_posix()

    def save_screenshot(self, data: bytes) -> str:
        self._screens += 1
        p = self.run_dir / "screens" / f"{self._screens:03d}.png"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(data)
        return self.rel(p)

    def save_hierarchy(self, xml: str) -> str:
        self._trees += 1
        p = self.run_dir / "hierarchy" / f"{self._trees:03d}.xml"
        p.parent.mkdir(exist_ok=True)
        p.write_text(redact(xml), encoding="utf-8")
        return self.rel(p)

    def save_log(self, text: str, name: str = "logcat.txt") -> str:
        p = self.run_dir / "logs" / name
        p.parent.mkdir(exist_ok=True)
        p.write_text(redact(text), encoding="utf-8")
        return self.rel(p)

    def append_step(self, record: dict[str, Any]) -> None:
        with (self.run_dir / "steps.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(_redact_obj(record), default=str, ensure_ascii=False) + "\n")

    def write_json(self, name: str, data: Any) -> str:
        p = self.run_dir / name
        p.write_text(json.dumps(_redact_obj(data), indent=2, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
        return self.rel(p)

    def write_text(self, name: str, text: str) -> str:
        p = self.run_dir / name
        p.write_text(redact(text), encoding="utf-8")
        return self.rel(p)

    def list_artifacts(self) -> list[str]:
        return sorted(self.rel(p) for p in self.run_dir.rglob("*") if p.is_file())


class SelfBootRegistry:
    """Emulators flutter-qa started. Stored as <out_dir>/.self-booted.json.

    ``device shutdown --self-booted`` only acts on serials listed here.
    """

    FILE = ".self-booted.json"

    def __init__(self, root: Path) -> None:
        self.root = root
        self.path = root / self.FILE

    def entries(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return [e for e in data.get("devices", []) if isinstance(e, dict) and "serial" in e]

    def _save(self, entries: list[dict[str, Any]]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"devices": entries}, indent=2) + "\n", encoding="utf-8")

    def add(self, serial: str, avd: str, pid: int | None) -> None:
        entries = [e for e in self.entries() if e["serial"] != serial]
        entries.append({"serial": serial, "avd": avd, "pid": pid, "booted_at": datetime.now(UTC).isoformat()})
        self._save(entries)

    def remove(self, serial: str) -> None:
        self._save([e for e in self.entries() if e["serial"] != serial])

    def get(self, serial: str) -> dict[str, Any] | None:
        for e in self.entries():
            if e["serial"] == serial:
                return e
        return None


def latest_run_dir(out_dir: Path) -> Path | None:
    if not out_dir.is_dir():
        return None
    runs = [p for p in out_dir.iterdir() if p.is_dir() and RUN_DIR_RE.match(p.name) and (p / "run.json").is_file()]
    return max(runs, key=lambda p: p.name) if runs else None


def parse_duration(text: str) -> timedelta:
    m = _DURATION_RE.match(text.strip().lower())
    if not m:
        raise ValueError(f"invalid duration '{text}' (use e.g. 30m, 12h, 7d, 2w)")
    n, unit = int(m.group(1)), m.group(2)
    return {
        "s": timedelta(seconds=n),
        "m": timedelta(minutes=n),
        "h": timedelta(hours=n),
        "d": timedelta(days=n),
        "w": timedelta(weeks=n),
    }[unit]


def clean_runs(
    out_dir: Path, older_than: timedelta, *, now: datetime | None = None, dry_run: bool = False
) -> list[Path]:
    """Delete run dirs under *out_dir* older than *older_than*. Nothing else is ever deleted.

    A directory qualifies only if it is a direct child of out_dir, not a symlink,
    named like a run id and contains run.json.
    """
    now = now or datetime.now(UTC)
    if not out_dir.is_dir():
        return []
    root = out_dir.resolve()
    removed: list[Path] = []
    for child in sorted(out_dir.iterdir()):
        if child.is_symlink() or not child.is_dir():
            continue
        started = run_started_at(child.name)
        if started is None or not (child / "run.json").is_file():
            continue
        if now - started <= older_than:
            continue
        if child.resolve().parent != root:
            continue
        if not dry_run:
            shutil.rmtree(child)
        removed.append(child)
    return removed
