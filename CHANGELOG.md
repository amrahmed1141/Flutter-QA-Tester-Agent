# Changelog

## Unreleased (V1 close, 2026-12-27)

### Added
- SMK-13 scan: `Unhandled Exception` from the Flutter engine (`dart_vm_initializer.cc`), HIGH,
  category `dart-unhandled-exception`, with the Dart stack as context. When SMK-12 reports the same error, only the
  SMK-13 finding is kept.
- Config `steps:` list (`- tap: <selector>`, `- long-press: <selector>`), the same as `--action`. It runs before
  any `--action` options.
- Fixture: a `throw_unhandled` tile (an un-awaited async `StateError('seeded unhandled exception')`).
- `examples/configs/seeded-crash.yaml` and `examples/configs/seeded-unhandled.yaml`.
- A real captured logcat fixture `tests/fixtures/logcat/unhandled_run.txt`, plus unit and device tests for both seeded runs.

### Real results (Mac, qa_small)
- Clean run: 13/13 PASSED (exit 0). Seeded crash from a config step: SMK-A01 PASSED, SMK-09 FAILED CRITICAL (exit 1).
  Seeded unhandled exception: SMK-13 FAILED HIGH (exit 1).
- Unit tests: 136 passed, coverage 91%. Device tests: 7 passed in 313.81 s.

## 0.1.0 (2026-12-27): Phase 1, Android smoke

### Added
- `flutter-qa` CLI (Typer): `doctor`, `device list|boot|shutdown`, `app install|launch`, `capture screenshot|logs`,
  `test`, `report --latest`, `clean --older-than`, `config validate|schema`.
- Android smoke engine with 12 cases plus reset/action cases, evidence-backed TestCases and Findings, and report.json and report.md.
- Logcat scanners: crash (CRITICAL), ANR (HIGH), RenderFlex overflow (MEDIUM), Flutter framework errors (HIGH).
- Self-booted emulator registry. Shutdown is limited to emulators flutter-qa booted.
- Config schema with secret-literal rejection, `*_env` names and future-block warnings.
- Redaction of registered env values, JWTs, bearer tokens, e-mails and phones.
- Fixture Flutter app with a planted native crash and a below-400 dp overflow, plus device integration tests.
- CI workflow (ruff, mypy, unit tests with ≥85% coverage) on macOS, Ubuntu and Windows.

### Real results (Mac, qa_small)
- Unit tests: 121 passed, coverage 91%. Device tests: 5 passed.
- Clean run: 12/12 PASSED (exit 0). Crash run: FAILED with a CRITICAL `FATAL EXCEPTION` (exit 1). Overflow run: FAILED with a
  MEDIUM "A RenderFlex overflowed by 40 pixels on the right." (exit 1). No device: BLOCKED (exit 2).

### Known requirement
- APKs under test must be built with `--dart-define=flutter.inspector.structuredErrors=false`, or Flutter debug
  builds send framework errors to the VM service instead of logcat. See docs/PROGRESS.md.
