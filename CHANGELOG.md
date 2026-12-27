# Changelog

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
