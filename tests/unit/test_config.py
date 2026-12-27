from pathlib import Path

import pytest

from flutter_qa.config.loader import ConfigError, config_from_cli, load_config
from flutter_qa.config.schema import QAConfig, json_schema

ROOT = Path(__file__).resolve().parents[2]
GOOD = """
version: 1
app: {name: fixture, android_package: dev.flutterqa.fixture}
input: {mode: apk, apk: app.apk}
environment: {name: local}
targets: [{platform: android, device: qa_small}]
reporting: {formats: [markdown, json], out_dir: out/runs}
"""


def write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "flutter-qa.yaml"
    p.write_text(text)
    return p


def test_example_config_is_valid() -> None:
    loaded = load_config(ROOT / "examples" / "configs" / "apk-only.yaml")
    assert loaded.config.app.android_package == "dev.flutterqa.fixture"
    assert loaded.config.input.apk is not None and loaded.config.input.apk.endswith("app-debug.apk")
    assert Path(loaded.config.input.apk).is_absolute()
    assert loaded.warnings == []


def test_good_config(tmp_path: Path) -> None:
    loaded = load_config(write(tmp_path, GOOD))
    cfg = loaded.config
    assert cfg.targets[0].device == "qa_small"
    assert cfg.reporting.out_dir == "out/runs"
    assert cfg.input.apk == str((tmp_path / "app.apk").resolve())


def test_defaults(tmp_path: Path) -> None:
    cfg = load_config(
        write(tmp_path, "version: 1\napp: {name: a, android_package: com.a.b}\ninput: {mode: apk, apk: /x.apk}\n")
    ).config
    assert cfg.environment.name == "default"
    assert cfg.targets[0].device == "auto" and cfg.targets[0].platform == "android"
    assert cfg.reporting.formats == ["markdown", "json"]
    assert cfg.input.apk == "/x.apk"


def test_future_blocks_warn(tmp_path: Path) -> None:
    loaded = load_config(write(tmp_path, GOOD + "ai: {provider: x}\nscenarios: []\nios: {}\n"))
    assert sorted(loaded.config.deferred) == ["ai", "ios", "scenarios"]
    assert len(loaded.warnings) == 3
    assert all("not supported yet" in w for w in loaded.warnings)


def test_unknown_field_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as info:
        load_config(write(tmp_path, GOOD + "bogus: 1\n"))
    assert "bogus" in str(info.value)


def test_bad_values(tmp_path: Path) -> None:
    bad = GOOD.replace("dev.flutterqa.fixture", "not a package").replace("version: 1", "version: 2")
    with pytest.raises(ConfigError) as info:
        load_config(write(tmp_path, bad))
    msg = str(info.value)
    assert "version" in msg and "app.android_package" in msg


def test_apk_mode_requires_apk(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as info:
        load_config(write(tmp_path, GOOD.replace("{mode: apk, apk: app.apk}", "{mode: apk}")))
    assert "requires input.apk" in str(info.value)


def test_source_mode_requires_project(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="requires input.project"):
        load_config(write(tmp_path, GOOD.replace("{mode: apk, apk: app.apk}", "{mode: source}")))
    cfg = load_config(write(tmp_path, GOOD.replace("{mode: apk, apk: app.apk}", "{mode: hybrid, project: proj}")))
    assert cfg.config.input.project == str((tmp_path / "proj").resolve())


def test_secret_literal_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as info:
        load_config(write(tmp_path, GOOD + "auth: {username: qa, password: hunter2}\n"))
    msg = str(info.value)
    assert "auth.password" in msg and "use *_env" in msg
    assert "hunter2" not in msg


@pytest.mark.parametrize("key", ["api_key", "token", "client_secret", "otp"])
def test_secret_literal_keys(tmp_path: Path, key: str) -> None:
    with pytest.raises(ConfigError, match="use \\*_env"):
        load_config(write(tmp_path, GOOD + f"environment2:\n  nested: [{{ {key}: abc123 }}]\n"))


def test_env_name_fields_allowed(tmp_path: Path) -> None:
    loaded = load_config(write(tmp_path, GOOD + "auth: {password_env: QA_PASSWORD, token_env: QA_TOKEN}\n"))
    assert loaded.env_names == ["QA_PASSWORD", "QA_TOKEN"]
    assert "auth" in loaded.config.deferred


def test_env_name_must_be_a_name(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="invalid env var name"):
        load_config(write(tmp_path, GOOD + "auth: {password_env: 'not a name!'}\n"))


def test_ios_target_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="iOS targets are not supported"):
        load_config(write(tmp_path, GOOD.replace("platform: android", "platform: ios")))


def test_deferred_is_reserved(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="reserved"):
        load_config(write(tmp_path, GOOD + "deferred: {}\n"))


def test_loader_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.yaml")
    with pytest.raises(ConfigError, match="empty"):
        load_config(write(tmp_path, ""))
    with pytest.raises(ConfigError, match="mapping"):
        load_config(write(tmp_path, "- a\n- b\n"))
    with pytest.raises(ConfigError, match=r"YAML syntax error \(line 3"):
        load_config(write(tmp_path, "version: 1\napp: [unclosed\n"))


def test_config_from_cli(tmp_path: Path) -> None:
    cfg = config_from_cli(tmp_path / "a.apk", "dev.flutterqa.fixture", "emulator-5554")
    assert cfg.app.name == "fixture" and cfg.targets[0].device == "emulator-5554"
    assert isinstance(cfg, QAConfig)
    with pytest.raises(ConfigError, match="android_package"):
        config_from_cli(tmp_path / "a.apk", "bad package")


def test_json_schema() -> None:
    schema = json_schema()
    assert "deferred" not in schema["properties"]
    assert {"version", "app", "input"} <= set(schema["required"])


@pytest.mark.parametrize("name", ["seeded-crash.yaml", "seeded-unhandled.yaml"])
def test_seeded_example_configs(name: str) -> None:
    loaded = load_config(ROOT / "examples" / "configs" / name)
    expected = {"seeded-crash.yaml": ["long-press:appbar_title"], "seeded-unhandled.yaml": ["tap:throw_unhandled"]}
    assert loaded.config.step_actions == expected[name] and loaded.warnings == []


def test_steps_tap_and_long_press(tmp_path: Path) -> None:
    cfg = load_config(
        write(tmp_path, GOOD + "steps:\n  - tap: open_overflow\n  - long-press: ' appbar_title '\n")
    ).config
    assert cfg.step_actions == ["tap:open_overflow", "long-press:appbar_title"]
    assert load_config(write(tmp_path, GOOD)).config.steps == []


@pytest.mark.parametrize(
    ("steps", "msg"),
    [
        ("  - swipe: x\n", "unknown step 'swipe'"),
        ("  - {tap: a, long-press: b}\n", "exactly one of"),
        ("  - {}\n", "exactly one of"),
        ("  - tap: '  '\n", "needs a selector"),
        ("  - tap: [a, b]\n", "steps"),
        ("  - flow: {login: x}\n", "steps"),
    ],
)
def test_bad_steps_rejected(tmp_path: Path, steps: str, msg: str) -> None:
    with pytest.raises(ConfigError, match=msg):
        load_config(write(tmp_path, GOOD + "steps:\n" + steps))
