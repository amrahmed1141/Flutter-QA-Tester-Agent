# flutter-qa: Flutter AI QA Agent

A command-line QA agent for Flutter apps. **Phase 1** (this release) runs an
Android smoke test on an emulator and writes a report:

install APK → launch → confirm foreground → wait for idle → screenshot →
UI hierarchy → optional tap/long-press → 10 s log soak → logcat scans
(crash, ANR, RenderFlex overflow, Flutter framework errors) →
`report.json` + `report.md`.

No AI, no Maestro and no iOS actions in Phase 1 (the doctor only *reports* iOS tools).

## Install

```bash
export PATH="$HOME/.local/bin:$PATH"     # where uv lives on this Mac (session only)
uv sync --dev
uv run flutter-qa --help
```

Needs Python 3.12+, the Android SDK (platform-tools, emulator, cmdline-tools) and an
AVD. See [docs/setup-macos.md](docs/setup-macos.md), [docs/setup-windows.md](docs/setup-windows.md)
and [docs/android-emulator.md](docs/android-emulator.md).

## Commands

```text
flutter-qa doctor [--json]                      # exit 0 only if the Android Phase 1 checks pass
flutter-qa device list                          # adb devices + AVDs (+ booted iOS sims, list only)
flutter-qa device boot --avd qa_small [--headless]
flutter-qa device shutdown --self-booted        # only emulators flutter-qa booted
flutter-qa app install --apk PATH [--package PKG] [--device S]
flutter-qa app launch --package PKG [--device S]
flutter-qa capture screenshot [--device S] [--out PATH]
flutter-qa capture logs --package PKG --seconds N [--out PATH]
flutter-qa test (--config FILE | --apk PATH --package PKG) [--device S] [--boot AVD] [--reset]
                [--action tap:<selector>] [--action long-press:<selector>]
flutter-qa report --latest [--json]
flutter-qa clean --older-than 7d [--dry-run]    # deletes ONLY run dirs under out_dir
flutter-qa config validate FILE | flutter-qa config schema
```

`--action` (repeatable) runs after the hierarchy step. A selector matches a node's
text, content-desc (Flutter semantics label) or resource-id (Flutter
`Semantics(identifier: ...)`).

### Exit codes (`test`)

| code | meaning |
|---|---|
| 0 | all cases passed |
| 1 | at least one case failed (crash, overflow, ...) |
| 2 | blocked: no usable device (also click's usage-error code) |
| 3 | error / incomplete (a tool step errored or a case was blocked) |
| 64 | bad arguments or config |

## Config

```yaml
version: 1
app: {name: fixture, android_package: dev.flutterqa.fixture}
input: {mode: apk, apk: path/to/app.apk}      # relative to the config file
environment: {name: local}
targets: [{platform: android, device: auto}]  # auto | AVD name | adb serial
reporting: {formats: [markdown, json], out_dir: .flutter-qa/runs}
```

Secrets are never written in a config: a key that looks like a secret
(password, token, secret, key, otp, ...) must be `<name>_env` and hold the
**name** of an environment variable. Literal values are rejected. Blocks for later
phases (`ai`, `scenarios`, `ios`, `testflight`, `exploratory`, `visual`, ...) are
accepted with a "not supported yet" warning.

## Run directory

`.flutter-qa/runs/<UTC yyyymmdd-HHMMSS>-<app>/`:
`run.json`, `steps.jsonl`, `screens/NNN.png`, `hierarchy/NNN.xml`, `logs/logcat.txt`,
`report.json`, `report.md`. The self-booted emulator registry is
`.flutter-qa/runs/.self-booted.json`.

## Safety rules built in

- Only emulators flutter-qa booted (recorded in the registry, and still running the same AVD) can be shut down.
- An emulator plus an iOS simulator running together is a doctor **warning**; nothing is killed.
- install / uninstall / `pm clear` only ever target the configured package; `test` refuses an APK whose
  package (read with aapt2) differs.
- Every subprocess goes through `flutter_qa.util.proc`: list args, no shell, a timeout on every call.
- Logs, hierarchy XML, steps and reports are redacted (registered env values, JWTs, bearer tokens,
  e-mails, phone numbers). The doctor never prints env values.

## Important: Flutter framework errors in logcat

Flutter **debug** builds default `flutter.inspector.structuredErrors` to true. Framework errors
(RenderFlex overflow, `EXCEPTION CAUGHT BY ...`) are then sent to the Dart VM service for IDEs and
are **not printed to logcat**, so no logcat-based tool can see them. Build the APK under test with:

```bash
flutter build apk --debug --dart-define=flutter.inspector.structuredErrors=false
```

This is a Phase 1 requirement (approved). RenderFlex overflow is only reported in debug builds at all;
profile/release builds can only be scanned for crashes and ANRs. Later-phase idea: read `Flutter.Error`
events straight from the Dart VM service, so the flag is no longer needed.

## Fixture app

`examples/fixture_app` is a small Flutter app with planted bugs used by the device tests:
long-press the AppBar title → native crash (`FATAL EXCEPTION`); "Overflow demo" → a Row that
overflows below 400 dp (40 px on qa_small).

```bash
(cd examples/fixture_app && flutter build apk --debug --dart-define=flutter.inspector.structuredErrors=false)
uv run flutter-qa device boot --avd qa_small --headless
uv run flutter-qa test --apk examples/fixture_app/build/app/outputs/flutter-apk/app-debug.apk \
    --package dev.flutterqa.fixture --device emulator-5554
QA_TEST_SERIAL=emulator-5554 uv run pytest -m device
uv run flutter-qa device shutdown --self-booted
```

## Development

```bash
uv run ruff check . && uv run mypy src && uv run pytest -m "not device" --cov=flutter_qa
```

Progress and real outputs: [docs/PROGRESS.md](docs/PROGRESS.md).
