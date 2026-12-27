"""Run an engine and write run.json, steps.jsonl, report.json and report.md."""

from __future__ import annotations

import platform
from datetime import UTC, datetime
from typing import Any

from flutter_qa import __version__
from flutter_qa.engines.base import Engine
from flutter_qa.report.models import (
    AppSummary,
    DeviceSummary,
    Report,
    compute_verdict,
    count_cases,
)
from flutter_qa.report.render_md import render_markdown
from flutter_qa.run.context import RunContext


def run_meta(ctx: RunContext, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "run_id": ctx.run_id,
        "tool_version": __version__,
        "started_at": ctx.started_at.isoformat(),
        "app": {"name": ctx.app_name, "package": ctx.package, "apk": str(ctx.apk) if ctx.apk else None},
        "environment": ctx.environment,
        "device": ctx.controller.serial if ctx.controller else None,
        "device_reason": ctx.device_reason,
        "self_booted": ctx.self_booted,
        "reset": ctx.reset,
        "actions": [str(a) for a in ctx.actions],
        "host": {"os": platform.system(), "release": platform.release(), "arch": platform.machine()},
        **(extra or {}),
    }


def execute(ctx: RunContext, engine: Engine, formats: list[str] | None = None) -> Report:
    formats = formats or ["markdown", "json"]
    ctx.artifacts.write_json("run.json", run_meta(ctx, {"status": "running"}))
    result = engine.run(ctx)
    finished = datetime.now(UTC)
    cov = count_cases(result.cases)
    if result.semantics is not None:
        cov.semantics_clickable = result.semantics.clickable
        cov.semantics_labeled = result.semantics.labeled
        cov.semantics_ratio = result.semantics.ratio
    device = None
    if ctx.device is not None:
        d = ctx.device
        device = DeviceSummary(
            id=d.id,
            platform=d.platform,
            name=d.name,
            os_version=d.os_version,
            width_px=d.width_px,
            height_px=d.height_px,
            density=d.density,
            width_dp=d.width_dp,
            state=d.state,
            self_booted=ctx.self_booted,
        )
    verdict = compute_verdict(result.cases)
    report = Report(
        tool_version=__version__,
        run_id=ctx.run_id,
        run_dir=str(ctx.artifacts.run_dir),
        app=AppSummary(name=ctx.app_name, package=ctx.package, apk=str(ctx.apk) if ctx.apk else None),
        environment=ctx.environment,
        device=device,
        coverage=cov,
        cases=result.cases,
        findings=result.findings,
        started_at=ctx.started_at,
        finished_at=finished,
        verdict=verdict,
        notes=result.notes,
        log_excerpt=result.log_excerpt,
    )
    ctx.artifacts.write_json(
        "run.json",
        run_meta(ctx, {"status": "finished", "finished_at": finished.isoformat(), "verdict": verdict.value}),
    )
    planned = ["report.json"] if "json" in formats else []
    planned += ["report.md"] if "markdown" in formats else []
    report.artifacts = sorted(set(ctx.artifacts.list_artifacts()) | set(planned))
    if "json" in formats:
        ctx.artifacts.write_json("report.json", report.model_dump(mode="json"))
    if "markdown" in formats:
        ctx.artifacts.write_text("report.md", render_markdown(report))
    return report
