"""Everything an engine needs for one run."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from flutter_qa.devices.base import DeviceController, DeviceInfo
from flutter_qa.report.models import TestCase
from flutter_qa.run.artifacts import ArtifactStore

ActionKind = Literal["tap", "long-press"]


@dataclass(frozen=True)
class Action:
    """A Phase 1 post-launch interaction: tap or long-press a node by text, label or resource id."""

    kind: ActionKind
    selector: str

    @classmethod
    def parse(cls, text: str) -> Action:
        kind, sep, selector = text.partition(":")
        kind = kind.strip().lower()
        if not sep or not selector.strip():
            raise ValueError(f"invalid action '{text}': use tap:<selector> or long-press:<selector>")
        if kind == "tap":
            return cls("tap", selector.strip())
        if kind in ("long-press", "longpress", "long_press"):
            return cls("long-press", selector.strip())
        raise ValueError(f"unknown action '{kind}' (supported: tap, long-press)")

    def __str__(self) -> str:
        return f"{self.kind}:{self.selector}"


@dataclass
class SmokeTimings:
    foreground_s: float = 20.0
    idle_s: float = 15.0
    idle_interval_s: float = 1.0
    soak_s: float = 10.0
    action_settle_s: float = 3.0
    poll_s: float = 1.0


@dataclass
class RunContext:
    run_id: str
    app_name: str
    package: str
    apk: Path | None
    environment: str
    artifacts: ArtifactStore
    controller: DeviceController | None
    device: DeviceInfo | None = None
    device_reason: str | None = None
    self_booted: bool = False
    reset: bool = False
    actions: list[Action] = field(default_factory=list)
    timings: SmokeTimings = field(default_factory=SmokeTimings)
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    on_case: Callable[[TestCase], None] | None = None

    def step(self, **record: Any) -> None:
        self.artifacts.append_step({"ts": datetime.now(UTC).isoformat(), **record})
