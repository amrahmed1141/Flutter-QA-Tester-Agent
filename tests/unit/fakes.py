"""Test doubles: a scripted proc.run and a fake AdbClient."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from flutter_qa.util.proc import BytesResult, ProcResult

Responder = Callable[[list[str]], ProcResult | Exception]


def ok(stdout: str = "", stderr: str = "", code: int = 0) -> ProcResult:
    return ProcResult(args=[], code=code, stdout=stdout, stderr=stderr, duration_s=0.0)


class FakeRun:
    """Callable like proc.run; responses are chosen by the first rule whose key is in the joined args."""

    def __init__(self, rules: dict[str, ProcResult | Exception | Responder] | None = None) -> None:
        self.rules = rules or {}
        self.calls: list[list[str]] = []

    def __call__(self, args: Sequence[Any], *, timeout_s: float, **_: Any) -> ProcResult:
        argv = [str(a) for a in args]
        assert timeout_s > 0
        self.calls.append(argv)
        joined = " ".join(argv)
        for key, value in self.rules.items():
            if key in joined:
                out = value(argv) if callable(value) and not isinstance(value, ProcResult) else value
                if isinstance(out, Exception):
                    raise out
                return ProcResult(argv, out.code, out.stdout, out.stderr, 0.0)
        return ProcResult(argv, 0, "", "", 0.0)


class FakeBytes:
    def __init__(self, data: bytes = b"", code: int = 0) -> None:
        self.data = data
        self.code = code
        self.calls: list[list[str]] = []

    def __call__(self, args: Sequence[Any], *, timeout_s: float, **_: Any) -> BytesResult:
        argv = [str(a) for a in args]
        self.calls.append(argv)
        return BytesResult(argv, self.code, self.data, "", 0.0)


class FakeAdb:
    """Records AdbClient calls (without the adb/-s prefix) and returns scripted output."""

    def __init__(
        self,
        serial: str = "emulator-5554",
        responses: dict[str, str] | None = None,
        exec_data: dict[str, bytes] | None = None,
        devices: list[tuple[str, str]] | None = None,
        avd: str | None = "qa_small",
    ) -> None:
        self.serial = serial
        self.responses = responses or {}
        self.exec_data = exec_data or {}
        self._devices = devices if devices is not None else [(serial, "device")]
        self._avd = avd
        self.calls: list[tuple[str, ...]] = []

    def _resp(self, kind: str, args: tuple[str, ...]) -> ProcResult:
        self.calls.append((kind, *args))
        joined = " ".join((kind, *args))
        for key, value in self.responses.items():
            if key in joined:
                return ProcResult([kind, *args], 0, value, "", 0.0)
        return ProcResult([kind, *args], 0, "", "", 0.0)

    def shell(self, *args: str, timeout_s: float = 30.0) -> ProcResult:
        return self._resp("shell", args)

    def cmd(self, *args: str, timeout_s: float = 30.0) -> ProcResult:
        return self._resp("cmd", args)

    def emu(self, *args: str, timeout_s: float = 20.0) -> ProcResult:
        return self._resp("emu", args)

    def install(self, apk: Any, timeout_s: float = 300.0) -> ProcResult:
        return self._resp("install", (str(apk),))

    def uninstall(self, package: str, timeout_s: float = 60.0) -> ProcResult:
        return self._resp("uninstall", (package,))

    def exec_out(self, *args: str, timeout_s: float = 30.0) -> bytes:
        self.calls.append(("exec-out", *args))
        return self.exec_data.get(" ".join(args), b"")

    def getprop(self, name: str) -> str:
        return self._resp("shell", ("getprop", name)).stdout.strip()

    def devices(self) -> list[tuple[str, str]]:
        return list(self._devices)

    def avd_name(self) -> str | None:
        return self._avd

    def wait_for_boot(self, timeout_s: float = 240.0, poll_s: float = 2.0) -> bool:
        self.calls.append(("wait-for-boot",))
        return self.getprop("sys.boot_completed") == "1"

    def for_serial(self, serial: str) -> FakeAdb:
        return self
