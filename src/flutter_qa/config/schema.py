"""Pydantic schema for flutter-qa config files (Phase 1 subset).

Blocks reserved for later phases are accepted, kept aside and reported as
"not supported yet" warnings. Literal secrets are rejected: configs carry the
*name* of an environment variable in a ``*_env`` field instead.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FUTURE_BLOCKS: tuple[str, ...] = (
    "ai",
    "scenarios",
    "ios",
    "testflight",
    "exploratory",
    "visual",
    "accessibility",
    "auth",
    "maestro",
    "performance",
    "notifications",
    "api",
    "ci",
)

SECRET_KEY_RE = re.compile(
    r"(?:^|_)(?:password|passwd|pwd|passcode|pin|otp|token|secret|key|apikey|credential|credentials)(?:$|_)",
    re.IGNORECASE,
)
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")


def find_secret_literals(data: Any, path: str = "") -> list[str]:
    """Return config paths whose key looks like a secret and whose value is a literal."""
    problems: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            key_s = str(key)
            here = f"{path}.{key_s}" if path else key_s
            if key_s.lower().endswith("_env"):
                continue
            if SECRET_KEY_RE.search(key_s) and isinstance(value, (str, int, float)) and str(value) != "":
                problems.append(here)
            else:
                problems.extend(find_secret_literals(value, here))
    elif isinstance(data, list):
        for i, item in enumerate(data):
            problems.extend(find_secret_literals(item, f"{path}[{i}]"))
    return problems


def find_bad_env_names(data: Any, path: str = "") -> list[str]:
    problems: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            here = f"{path}.{key}" if path else str(key)
            if str(key).lower().endswith("_env"):
                if not isinstance(value, str) or not ENV_NAME_RE.match(value):
                    problems.append(here)
            else:
                problems.extend(find_bad_env_names(value, here))
    elif isinstance(data, list):
        for i, item in enumerate(data):
            problems.extend(find_bad_env_names(item, f"{path}[{i}]"))
    return problems


def collect_env_names(data: Any) -> list[str]:
    """All env-var NAMES referenced by ``*_env`` fields (their values get redacted)."""
    names: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            if str(key).lower().endswith("_env") and isinstance(value, str):
                names.append(value)
            else:
                names.extend(collect_env_names(value))
    elif isinstance(data, list):
        for item in data:
            names.extend(collect_env_names(item))
    return names


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppConfig(_Strict):
    name: str = Field(min_length=1)
    android_package: str

    @field_validator("android_package")
    @classmethod
    def _package(cls, v: str) -> str:
        if not PACKAGE_RE.match(v):
            raise ValueError(f"'{v}' is not a valid Android package name (e.g. com.example.app)")
        return v


class InputConfig(_Strict):
    mode: Literal["apk", "source", "hybrid"]
    apk: str | None = None
    project: str | None = None

    @model_validator(mode="after")
    def _required_paths(self) -> InputConfig:
        if self.mode == "apk" and not self.apk:
            raise ValueError("input.mode 'apk' requires input.apk (path to the .apk)")
        if self.mode in ("source", "hybrid") and not self.project:
            raise ValueError(f"input.mode '{self.mode}' requires input.project (Flutter project dir)")
        return self


class EnvironmentConfig(_Strict):
    name: str = "default"


class TargetConfig(_Strict):
    platform: Literal["android"] = "android"
    device: str = "auto"

    @field_validator("platform", mode="before")
    @classmethod
    def _platform(cls, v: Any) -> Any:
        if isinstance(v, str) and v.lower() == "ios":
            raise ValueError("iOS targets are not supported in Phase 1 (Android only)")
        return v


ReportFormat = Literal["markdown", "json"]
STEP_KINDS: tuple[str, ...] = ("tap", "long-press")


def _default_formats() -> list[ReportFormat]:
    return ["markdown", "json"]


class ReportingConfig(_Strict):
    formats: list[ReportFormat] = Field(default_factory=_default_formats)
    out_dir: str = ".flutter-qa/runs"


class QAConfig(_Strict):
    version: Literal[1]
    app: AppConfig
    input: InputConfig
    environment: EnvironmentConfig = Field(default_factory=EnvironmentConfig)
    targets: list[TargetConfig] = Field(default_factory=lambda: [TargetConfig()], min_length=1)
    reporting: ReportingConfig = Field(default_factory=ReportingConfig)
    steps: list[dict[str, str]] = Field(
        default_factory=list,
        description="Post-launch steps, same as --action: each item is 'tap: <selector>' or"
        " 'long-press: <selector>' (text, label or resource-id). Not a flow language.",
    )
    deferred: dict[str, Any] = Field(
        default_factory=dict,
        exclude=True,
        description="Blocks for later phases (filled by the loader, not written by users).",
    )

    @model_validator(mode="before")
    @classmethod
    def _pre(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if "deferred" in data:
            raise ValueError("'deferred' is reserved; remove it from the config")
        secrets = find_secret_literals(data)
        if secrets:
            raise ValueError(
                "literal secret value(s) at "
                + ", ".join(secrets)
                + ": never put secrets in the config; use a '<field>_env' key holding the"
                " NAME of an environment variable (use *_env)"
            )
        bad_env = find_bad_env_names(data)
        if bad_env:
            raise ValueError("invalid env var name at " + ", ".join(bad_env) + " (expected e.g. QA_PASSWORD)")
        data = dict(data)
        data["deferred"] = {k: data.pop(k) for k in list(data) if k in FUTURE_BLOCKS}
        return data

    @field_validator("steps")
    @classmethod
    def _steps(cls, v: list[dict[str, str]]) -> list[dict[str, str]]:
        for i, item in enumerate(v):
            if len(item) != 1:
                raise ValueError(f"steps[{i}]: use exactly one of 'tap: <selector>' or 'long-press: <selector>'")
            ((kind, selector),) = item.items()
            if kind not in STEP_KINDS:
                raise ValueError(f"steps[{i}]: unknown step '{kind}' (supported: tap, long-press)")
            if not selector.strip():
                raise ValueError(f"steps[{i}]: '{kind}' needs a selector")
        return v

    @property
    def step_actions(self) -> list[str]:
        """Steps as --action strings ('tap:<selector>'), in file order."""
        return [f"{kind}:{selector.strip()}" for item in self.steps for kind, selector in item.items()]

    @property
    def warnings(self) -> list[str]:
        return [f"'{k}' block is not supported yet (Phase 1); it is ignored" for k in self.deferred]


def json_schema() -> dict[str, Any]:
    schema = QAConfig.model_json_schema()
    schema.get("properties", {}).pop("deferred", None)
    schema["description"] = (
        "flutter-qa config (Phase 1). Future blocks " + ", ".join(FUTURE_BLOCKS) + " are accepted but ignored."
    )
    return schema
