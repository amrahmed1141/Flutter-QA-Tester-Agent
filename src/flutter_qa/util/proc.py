"""The only place flutter-qa starts subprocesses.

Rules enforced here:
* arguments are always a list (a plain string is rejected, there is no shell),
* every blocking call has a timeout,
* captured stdout/stderr is redacted before anyone sees it.

``spawn_daemon`` is the single exception to "always a timeout": it starts the
Android emulator, a long-lived process. Its callers bound every wait on it
(boot timeout) and terminate it themselves on failure.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from flutter_qa.util.redact import redact

Arg = str | os.PathLike[str]


class ProcError(RuntimeError):
    """Base class for subprocess problems."""


class ToolMissing(ProcError):
    def __init__(self, tool: str) -> None:
        super().__init__(f"tool not found: {tool}")
        self.tool = tool


class ProcTimeout(ProcError):
    def __init__(self, args: Sequence[str], timeout_s: float) -> None:
        super().__init__(f"timed out after {timeout_s:g}s: {' '.join(args)}")
        self.args_list = list(args)
        self.timeout_s = timeout_s


class ProcFailed(ProcError):
    def __init__(self, result: ProcResult) -> None:
        tail = (result.stderr or result.stdout).strip().splitlines()[-1:] or [""]
        super().__init__(f"exit {result.code}: {' '.join(result.args)}: {tail[0]}")
        self.result = result


@dataclass(frozen=True)
class ProcResult:
    args: list[str]
    code: int
    stdout: str
    stderr: str
    duration_s: float

    @property
    def ok(self) -> bool:
        return self.code == 0

    @property
    def output(self) -> str:
        """stdout and stderr together (many Android tools print to either)."""
        if self.stdout and self.stderr:
            return self.stdout.rstrip("\n") + "\n" + self.stderr
        return self.stdout or self.stderr


@dataclass(frozen=True)
class BytesResult:
    args: list[str]
    code: int
    data: bytes
    stderr: str
    duration_s: float

    @property
    def ok(self) -> bool:
        return self.code == 0


def _argv(args: Sequence[Arg]) -> list[str]:
    if isinstance(args, (str, bytes)):
        raise TypeError("args must be a list of arguments, not a string (no shell is used)")
    argv = [os.fspath(a) for a in args]
    if not argv:
        raise ValueError("args must not be empty")
    exe = argv[0]
    if os.sep in exe or (os.altsep is not None and os.altsep in exe):
        if not Path(exe).exists():
            raise ToolMissing(exe)
    else:
        found = shutil.which(exe)
        if found is None:
            raise ToolMissing(exe)
        argv[0] = found
    return argv


def _env(env: Mapping[str, str] | None) -> dict[str, str] | None:
    if env is None:
        return None
    merged = dict(os.environ)
    merged.update(env)
    return merged


def run(
    args: Sequence[Arg],
    *,
    timeout_s: float,
    check: bool = False,
    env: Mapping[str, str] | None = None,
    cwd: str | os.PathLike[str] | None = None,
) -> ProcResult:
    """Run a command to completion and return its redacted text output."""
    argv = _argv(args)
    start = time.monotonic()
    try:
        cp = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            env=_env(env),
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            shell=False,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ToolMissing(argv[0]) from exc
    except subprocess.TimeoutExpired as exc:
        raise ProcTimeout(argv, timeout_s) from exc
    result = ProcResult(
        args=argv,
        code=cp.returncode,
        stdout=redact(cp.stdout or ""),
        stderr=redact(cp.stderr or ""),
        duration_s=round(time.monotonic() - start, 3),
    )
    if check and not result.ok:
        raise ProcFailed(result)
    return result


def run_bytes(args: Sequence[Arg], *, timeout_s: float) -> BytesResult:
    """Run a command whose stdout is binary (e.g. ``adb exec-out screencap -p``)."""
    argv = _argv(args)
    start = time.monotonic()
    try:
        cp = subprocess.run(
            argv,
            capture_output=True,
            timeout=timeout_s,
            stdin=subprocess.DEVNULL,
            shell=False,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ToolMissing(argv[0]) from exc
    except subprocess.TimeoutExpired as exc:
        raise ProcTimeout(argv, timeout_s) from exc
    return BytesResult(
        args=argv,
        code=cp.returncode,
        data=cp.stdout or b"",
        stderr=redact((cp.stderr or b"").decode("utf-8", errors="replace")),
        duration_s=round(time.monotonic() - start, 3),
    )


def spawn_daemon(args: Sequence[Arg], *, log_path: Path) -> subprocess.Popen[bytes]:
    """Start a long-lived background process (the emulator), detached from this CLI.

    Output goes to *log_path*. The caller owns the process: it must bound every
    wait on it and terminate it if startup fails.
    """
    argv = _argv(args)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("ab")
    kwargs: dict[str, object] = {}
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True
    try:
        process: subprocess.Popen[bytes] = subprocess.Popen(
            argv,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            shell=False,
            **kwargs,  # type: ignore[call-overload]
        )
        return process
    except FileNotFoundError as exc:
        raise ToolMissing(argv[0]) from exc
    finally:
        log.close()
