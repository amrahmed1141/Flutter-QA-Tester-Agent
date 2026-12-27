"""Platform-neutral device types and the controller protocol."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

_BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


class DeviceError(RuntimeError):
    """A device operation failed in a way the user can act on."""


class NotSelfBooted(DeviceError):
    """Refusal to shut down a device flutter-qa did not start."""


@dataclass(frozen=True)
class Bounds:
    left: int
    top: int
    right: int
    bottom: int

    @classmethod
    def parse(cls, text: str) -> Bounds | None:
        m = _BOUNDS_RE.fullmatch(text.strip())
        if not m:
            return None
        left, top, right, bottom = (int(g) for g in m.groups())
        return cls(left, top, right, bottom)

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2


@dataclass
class DeviceInfo:
    id: str
    platform: str
    name: str
    os_version: str
    width_px: int | None
    height_px: int | None
    density: int | None
    state: str

    @property
    def width_dp(self) -> float | None:
        if self.width_px is None or not self.density:
            return None
        return round(self.width_px * 160 / self.density, 1)


@dataclass
class UiNode:
    id: str
    text: str
    label: str
    resource_id: str
    cls: str
    bounds: Bounds | None
    clickable: bool
    scrollable: bool
    enabled: bool
    focused: bool
    checked: bool
    children: list[UiNode] = field(default_factory=list)
    package: str = ""
    long_clickable: bool = False

    def walk(self) -> Iterator[UiNode]:
        yield self
        for child in self.children:
            yield from child.walk()

    def matches(self, selector: str) -> bool:
        """True if *selector* equals this node's text, label (content-desc) or resource id.

        Resource ids match with or without the ``package:id/`` prefix.
        """
        if not selector:
            return False
        rid_short = self.resource_id.split(":id/", 1)[-1]
        return selector in (self.text, self.label, self.resource_id, rid_short)

    def find(self, selector: str) -> UiNode | None:
        for node in self.walk():
            if node.matches(selector):
                return node
        return None


@dataclass
class HierarchySnapshot:
    """Result of a hierarchy dump: XML + parsed tree, or None with a reason."""

    xml: str | None
    root: UiNode | None
    reason: str | None
    attempts: int


class LogCapture(Protocol):
    def collect(self) -> str: ...


class DeviceController(Protocol):
    """What an engine may do with a device. Android implements it in Phase 1."""

    @property
    def serial(self) -> str: ...
    @property
    def package(self) -> str: ...

    def install(self, apk: Path) -> str: ...
    def uninstall(self) -> str: ...
    def launch(self) -> str: ...
    def stop(self) -> str: ...
    def reset(self) -> str: ...
    def is_foreground(self) -> tuple[bool, str]: ...
    def pid(self) -> int | None: ...
    def screenshot(self) -> bytes: ...
    def hierarchy(self) -> HierarchySnapshot: ...
    def tap(self, x: int, y: int) -> None: ...
    def long_press(self, x: int, y: int, duration_ms: int = 1500) -> None: ...
    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None: ...
    def type_text(self, text: str) -> None: ...
    def back(self) -> None: ...
    def start_log_capture(self) -> LogCapture: ...
    def device_info(self) -> DeviceInfo: ...
    def boot_completed(self) -> bool: ...
