"""Load and validate config files with friendly error messages."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from flutter_qa.config.schema import AppConfig, InputConfig, QAConfig, TargetConfig, collect_env_names


class ConfigError(Exception):
    """A config problem, already phrased for the user."""


@dataclass
class LoadedConfig:
    config: QAConfig
    path: Path | None
    warnings: list[str] = field(default_factory=list)
    env_names: list[str] = field(default_factory=list)


def format_validation_error(exc: ValidationError, source: str) -> str:
    lines = [f"{source}: invalid config ({exc.error_count()} problem(s))"]
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "(top level)"
        msg = str(err["msg"]).removeprefix("Value error, ")
        lines.append(f"  - {loc}: {msg}")
    return "\n".join(lines)


def _parse_yaml(text: str, source: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark is not None else ""
        problem = getattr(exc, "problem", None) or str(exc)
        raise ConfigError(f"{source}: YAML syntax error{where}: {problem}") from exc


def load_config(path: str | Path) -> LoadedConfig:
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"config file not found: {p}")
    raw = _parse_yaml(p.read_text(encoding="utf-8"), str(p))
    if raw is None:
        raise ConfigError(f"{p}: config file is empty")
    if not isinstance(raw, dict):
        raise ConfigError(f"{p}: top level must be a mapping (key: value), got {type(raw).__name__}")
    try:
        cfg = QAConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(format_validation_error(exc, str(p))) from exc
    base = p.resolve().parent
    if cfg.input.apk and not Path(cfg.input.apk).is_absolute():
        cfg.input.apk = str((base / cfg.input.apk).resolve())
    if cfg.input.project and not Path(cfg.input.project).is_absolute():
        cfg.input.project = str((base / cfg.input.project).resolve())
    return LoadedConfig(config=cfg, path=p, warnings=cfg.warnings, env_names=collect_env_names(raw))


def config_from_cli(apk: str | Path, package: str, device: str | None = None, name: str | None = None) -> QAConfig:
    """Build an in-memory config for ``flutter-qa test --apk ... --package ...``."""
    try:
        return QAConfig(
            version=1,
            app=AppConfig(name=name or package.rsplit(".", 1)[-1], android_package=package),
            input=InputConfig(mode="apk", apk=str(Path(apk).resolve())),
            targets=[TargetConfig(device=device or "auto")],
        )
    except ValidationError as exc:
        raise ConfigError(format_validation_error(exc, "command line")) from exc
