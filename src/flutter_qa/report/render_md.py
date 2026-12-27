"""Render a :class:`Report` as Markdown (Jinja2)."""

from __future__ import annotations

from jinja2 import Environment, PackageLoader, StrictUndefined

from flutter_qa.report.models import SEVERITY_ORDER, Report
from flutter_qa.util.redact import redact


def _cell(value: object) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r", "").replace("\n", "<br>")


def _env() -> Environment:
    env = Environment(
        loader=PackageLoader("flutter_qa.report", "templates"),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,  # noqa: S701 - Markdown output, not HTML
    )
    env.filters["cell"] = _cell
    return env


def render_markdown(report: Report) -> str:
    findings = sorted(report.findings, key=lambda f: (SEVERITY_ORDER.index(f.severity), f.id))
    text = _env().get_template("report.md.j2").render(r=report, findings=findings)
    return redact(text)
