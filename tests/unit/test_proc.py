import sys

import pytest

from flutter_qa.util import proc, redact


def test_run_captures_output() -> None:
    res = proc.run([sys.executable, "-c", "print('hi'); import sys; print('err', file=sys.stderr)"], timeout_s=30)
    assert res.ok and res.stdout.strip() == "hi" and res.stderr.strip() == "err"
    assert "hi" in res.output and "err" in res.output
    assert res.duration_s >= 0


def test_string_args_rejected() -> None:
    with pytest.raises(TypeError):
        proc.run("echo hi", timeout_s=5)  # type: ignore[arg-type]


def test_empty_args_rejected() -> None:
    with pytest.raises(ValueError):
        proc.run([], timeout_s=5)


def test_missing_tool() -> None:
    with pytest.raises(proc.ToolMissing):
        proc.run(["definitely-not-a-real-tool-xyz"], timeout_s=5)
    with pytest.raises(proc.ToolMissing):
        proc.run(["/no/such/dir/tool"], timeout_s=5)


def test_timeout() -> None:
    with pytest.raises(proc.ProcTimeout):
        proc.run([sys.executable, "-c", "import time; time.sleep(5)"], timeout_s=0.5)


def test_check_raises_on_failure() -> None:
    with pytest.raises(proc.ProcFailed) as info:
        proc.run([sys.executable, "-c", "import sys; print('boom'); sys.exit(3)"], timeout_s=30, check=True)
    assert info.value.result.code == 3


def test_output_is_redacted() -> None:
    redact.register("super-secret-123")
    res = proc.run([sys.executable, "-c", "print('x super-secret-123 y')"], timeout_s=30)
    assert "super-secret-123" not in res.stdout


def test_env_is_merged() -> None:
    res = proc.run(
        [sys.executable, "-c", "import os; print(os.environ['FQA_TEST_VAR'])"], timeout_s=30, env={"FQA_TEST_VAR": "v1"}
    )
    assert res.stdout.strip() == "v1"


def test_run_bytes() -> None:
    res = proc.run_bytes([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'\\x89PNG')"], timeout_s=30)
    assert res.ok and res.data == b"\x89PNG"
    with pytest.raises(proc.ProcTimeout):
        proc.run_bytes([sys.executable, "-c", "import time; time.sleep(5)"], timeout_s=0.5)
    with pytest.raises(proc.ToolMissing):
        proc.run_bytes(["definitely-not-a-real-tool-xyz"], timeout_s=5)


def test_spawn_daemon(tmp_path) -> None:  # type: ignore[no-untyped-def]
    log = tmp_path / "d.log"
    p = proc.spawn_daemon([sys.executable, "-c", "print('daemon up')"], log_path=log)
    assert p.wait(timeout=30) == 0
    assert "daemon up" in log.read_text()
    with pytest.raises(proc.ToolMissing):
        proc.spawn_daemon(["definitely-not-a-real-tool-xyz"], log_path=log)
