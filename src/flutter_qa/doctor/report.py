"""Render doctor results as a table or JSON."""

from __future__ import annotations

import json
from dataclasses import asdict

from rich.console import Console
from rich.table import Table

from flutter_qa.doctor.checks import Check, CheckStatus, exit_code
from flutter_qa.util.redact import redact

_STYLE = {
    CheckStatus.OK: "green",
    CheckStatus.WARN: "yellow",
    CheckStatus.FAIL: "bold red",
    CheckStatus.SKIP: "dim",
    CheckStatus.INFO: "cyan",
}


def to_json(checks: list[Check]) -> str:
    data = {
        "ok": exit_code(checks) == 0,
        "checks": [{**asdict(c), "status": c.status.value} for c in checks],
    }
    return redact(json.dumps(data, indent=2))


def render(checks: list[Check], console: Console) -> None:
    table = Table(title="flutter-qa doctor", show_lines=False)
    for col in ("check", "status", "detail", "fix", "phase"):
        table.add_column(col)
    for c in checks:
        table.add_row(
            c.id + (" *" if c.required else ""),
            f"[{_STYLE[c.status]}]{c.status.value}[/]",
            redact(c.detail),
            redact(c.fix),
            str(c.phase),
        )
    console.print(table)
    code = exit_code(checks)
    summary = {s: sum(1 for c in checks if c.status == s) for s in CheckStatus}
    parts = ", ".join(f"{n} {s.value}" for s, n in summary.items() if n)
    verdict = "[green]Android Phase 1 requirements met[/]" if code == 0 else "[bold red]required checks failed[/]"
    console.print(f"{parts}. {verdict} (* = required)")
