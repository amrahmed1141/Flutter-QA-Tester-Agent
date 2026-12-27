# PROGRESS: Flutter AI QA Agent

## Phase 1: Android smoke (done, waiting for review)

All outputs below are real runs on Amr's Mac on 2026-12-27 (times in run ids are UTC; Cairo is UTC+2).
Mac: Intel i5 4-core, 16 GB, macOS 26.6.2, uv 0.14.0, Python 3.12.16, Android SDK (adb 36.0.2,
emulator 36.5.2), AVD qa_small (720x1280 @ 320 dpi = 360x640 dp, API 36), Flutter 3.41.2.

### Features

- `flutter-qa doctor [--json]`: system, toolchain, Android SDK/adb/emulator/avdmanager/sdkmanager/AVDs/accel,
  Java, Maestro (Phase 2 warning), iOS tools (report only), emulator + iOS sim conflict warning.
  Exit 0 only if the required Android Phase 1 checks pass.
- `device list | boot --avd X [--headless] | shutdown --self-booted [--device S]` with a self-booted registry
  (`<out_dir>/.self-booted.json`). Shutdown refuses any serial that is not registered, or that now runs a
  different AVD.
- `app install | launch`, `capture screenshot | logs`.
- `test (--config | --apk --package) [--device] [--boot] [--reset] [--action tap:<sel> | long-press:<sel>]`:
  the smoke engine runs 12 cases (plus SMK-02R reset and SMK-Axx actions) and writes run.json, steps.jsonl,
  screens/NNN.png, hierarchy/NNN.xml, logs/logcat.txt, report.json and report.md.
- Logcat scanners: FATAL EXCEPTION (CRITICAL), ANR in <pkg> (HIGH), A RenderFlex overflowed (MEDIUM),
  EXCEPTION CAUGHT BY / Another exception was thrown (HIGH; an overflow is not double-counted).
- `report --latest [--json]`, `clean --older-than 7d [--dry-run]` (only run dirs: direct children named like a
  run id that contain run.json; never symlinks), `config validate | schema`.
- Config: pydantic, `extra=forbid`; future blocks are accepted with a warning; literal secrets are rejected
  ("use *_env"); `*_env` values are registered for redaction.
- Redaction everywhere: registered env values, JWTs, bearer tokens, e-mails, phones.
- Fixture app with planted bugs: a native crash (long-press the AppBar title) and an overflow below 400 dp.

### Files

`src/flutter_qa/`:
- `cli.py`
- `util/{proc,redact}.py`
- `config/{schema,loader}.py`
- `doctor/{checks,report}.py`
- `devices/{base,adb,android,hierarchy}.py`
- `engines/{base,scanners,smoke}.py`
- `run/{context,artifacts,runner}.py`
- `report/{models,render_md}.py` and `report/templates/report.md.j2`

Also:
- `tests/unit/*`, `tests/integration/test_android_smoke.py`, `tests/fixtures/{uiautomator,dumpsys,logcat}/`
  (captured from qa_small running the fixture app)
- `examples/fixture_app`, `examples/configs/apk-only.yaml`, `.github/workflows/ci.yml`

## IMPORTANT finding: Flutter debug builds hide framework errors from logcat

Flutter debug builds default `flutter.inspector.structuredErrors` to **true** on non-web platforms
(`WidgetInspectorService.isStructuredErrorsEnabled()` in `widget_inspector.dart`). Framework errors such as
RenderFlex overflow and `EXCEPTION CAUGHT BY ...` are then posted to the Dart VM service as `Flutter.Error`
events for IDEs, and are **not printed to logcat**.

This was verified on qa_small. With a plain `flutter build apk --debug`:
- the overflow stripe was visible on screen,
- `FlutterError.onError` fired ("A RenderFlex overflowed by 40 pixels on the right."),
- but logcat had zero `RenderFlex` lines, while a plain `debugPrint` from `main()` did appear.

After rebuilding with the define, the full error block appeared in logcat and the scanner found it.

**Requirement (approved by Amr for Phase 1):** build every APK under test with

```bash
flutter build apk --debug --dart-define=flutter.inspector.structuredErrors=false
```

- Without it, a debug run can be "clean" even when it has overflows. The report adds a note on debug builds
  when the framework scans find nothing.
- RenderFlex overflow is only reported in debug builds at all, so profile/release builds can only be scanned
  for crashes and ANRs (the report adds a note for those too).

**Later-phase idea:** read framework errors directly from the Dart VM service (subscribe to the `Extension`
stream for `Flutter.Error` events, using the VM service URI printed in logcat). This would remove the
build-flag requirement.

Crash check: the fixture's crash is thrown on the Android main looper from the platform-channel handler, so the
scanner sees a native `FATAL EXCEPTION: main` (AndroidRuntime), not a Flutter error. An exception thrown directly
inside a MethodCallHandler is caught and logged by the Flutter embedding and does not crash the app.

## Commands and real results

### ruff

```text
$ uv run ruff check . && uv run ruff format --check .
All checks passed!
53 files already formatted
EXIT=0
```

### mypy (strict)

```text
$ uv run mypy src
Success: no issues found in 27 source files
EXIT=0
```

### unit tests + coverage

```text
$ uv run pytest -m "not device" --cov=flutter_qa
src/flutter_qa/__init__.py                1      0      0      0   100%
src/flutter_qa/cli.py                   283    111     58      8    60%   74-77, 82-91, 119-152, 163-168, 193-195, 208-216, 226-238, 249-258, 270-285, 326, 336, 342, 343->348, 356-358, 363-364, 385, 406, 442
src/flutter_qa/config/__init__.py         0      0      0      0   100%
src/flutter_qa/config/loader.py          53      0     12      0   100%
src/flutter_qa/config/schema.py         118      1     50      1    99%   164
src/flutter_qa/devices/__init__.py        0      0      0      0   100%
src/flutter_qa/devices/adb.py           152      8     58      8    91%   69->71, 74->76, 86-89, 100->95, 150, 155->157, 160, 197->195, 199, 216
src/flutter_qa/devices/android.py       275      4     94      6    97%   49->48, 52->51, 273-275, 318->317, 339->338, 349, 351->353
src/flutter_qa/devices/base.py           84      1     12      1    98%   64
src/flutter_qa/devices/hierarchy.py      45      0      8      0   100%
src/flutter_qa/doctor/__init__.py         0      0      0      0   100%
src/flutter_qa/doctor/checks.py         220      8     60      2    96%   62-63, 75->74, 113, 164, 179-180, 431-432
src/flutter_qa/doctor/report.py          23      0      4      0   100%
src/flutter_qa/engines/__init__.py        0      0      0      0   100%
src/flutter_qa/engines/base.py           18      0      0      0   100%
src/flutter_qa/engines/scanners.py       72      0     22      0   100%
src/flutter_qa/engines/smoke.py         324     46     76     10    85%   130-131, 140-141, 148->150, 168-169, 170->exit, 177-179, 189-190, 199-201, 210-212, 237-238, 242, 268-270, 305-307, 313-315, 331, 371-372, 378-381, 387-388, 392-394, 408-411, 440
src/flutter_qa/report/__init__.py         0      0      0      0   100%
src/flutter_qa/report/models.py         119      0     14      0   100%
src/flutter_qa/report/render_md.py       15      0      0      0   100%
src/flutter_qa/run/__init__.py            0      0      0      0   100%
src/flutter_qa/run/artifacts.py         125      1     32      1    99%   178
src/flutter_qa/run/context.py            57      1      6      1    97%   31
src/flutter_qa/run/runner.py             36      0      8      2    95%   88->90, 90->92
src/flutter_qa/util/__init__.py           0      0      0      0   100%
src/flutter_qa/util/proc.py             110      7     18      2    93%   100, 138, 167, 190-191, 204-205
src/flutter_qa/util/redact.py            38      0     14      0   100%
TOTAL                                  2168    188    546     42    91%
====================== 121 passed, 5 deselected in 9.27s =======================
```


Coverage on the required modules: config 99–100%, devices/hierarchy 100%, report 100%, doctor 96–100%.
The total is 91% (required ≥85%).

### device integration tests

```text
$ QA_TEST_SERIAL=emulator-5554 uv run pytest -m device -v
tests/integration/test_android_smoke.py::test_smoke_all_passed_with_artifacts PASSED [ 20%]
tests/integration/test_android_smoke.py::test_crash_is_failed_critical PASSED [ 40%]
tests/integration/test_android_smoke.py::test_overflow_on_qa_small PASSED [ 60%]
tests/integration/test_android_smoke.py::test_reset_clears_app_data PASSED [ 80%]
tests/integration/test_android_smoke.py::test_no_device_is_blocked_exit_2 PASSED [100%]
================ 5 passed, 121 deselected in 220.06s (0:03:40) =================
EXIT=0
```

## Doctor (real output, Intel MacBook Pro, macOS 26.6.2)

Run with qa_small booted and the iOS 14 Pro Max simulator booted, so the conflict warning shows.
The SDK is found through `$ANDROID_HOME`; its value is not printed.

### doctor

```text
$ uv run flutter-qa doctor
                               flutter-qa doctor                                
┏━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━┳━━━━━━━┓
┃ check              ┃ status ┃ detail            ┃ fix                ┃ phase ┃
┡━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━╇━━━━━━━┩
│ system.os          │ ok     │ Darwin 25.6.0     │                    │ 1     │
│ system.arch        │ ok     │ x86_64            │                    │ 1     │
│ system.ram         │ ok     │ 16 GB RAM         │                    │ 1     │
│ system.disk *      │ ok     │ 105 GB free in    │                    │ 1     │
│                    │        │ home              │                    │       │
│ toolchain.python * │ ok     │ Python 3.12.16    │                    │ 1     │
│ toolchain.flutter  │ ok     │ Flutter 3.41.2    │                    │ 1     │
│                    │        │ (channel stable)  │                    │       │
│ toolchain.dart     │ ok     │ Dart 3.11.0       │                    │ 1     │
│ android.sdk *      │ ok     │ Android SDK found │                    │ 1     │
│                    │        │ via $ANDROID_HOME │                    │       │
│                    │        │ (value not        │                    │       │
│                    │        │ printed)          │                    │       │
│ android.adb *      │ ok     │ adb               │                    │ 1     │
│                    │        │ 36.0.2-14143358   │                    │       │
│ android.emulator * │ ok     │ emulator 36.5.2.0 │                    │ 1     │
│ android.avdmanager │ ok     │ avdmanager        │                    │ 1     │
│                    │        │ (cmdline-tools    │                    │       │
│                    │        │ 20.0)             │                    │       │
│ android.sdkmanager │ ok     │ sdkmanager 20.0   │                    │ 1     │
│ android.avds       │ ok     │ AVDs: Pixel_9,    │                    │ 1     │
│                    │        │ flutter_emulator, │                    │       │
│                    │        │ qa_small          │                    │       │
│ android.accel      │ ok     │ Hypervisor.Frame… │                    │ 1     │
│                    │        │ OS X Version 26.6 │                    │       │
│ android.devices    │ info   │ adb devices:      │                    │ 1     │
│                    │        │ emulator-5554     │                    │       │
│                    │        │ (device)          │                    │       │
│ java               │ ok     │ Java 17           │                    │ 1     │
│ maestro            │ warn   │ maestro 2.14.0    │                    │ 2     │
│                    │        │ (used from Phase  │                    │       │
│                    │        │ 2)                │                    │       │
│ ios.xcodebuild     │ ok     │ Xcode 26.2 Build  │                    │ 2     │
│                    │        │ version 17C52     │                    │       │
│ ios.simctl         │ ok     │ 16 simulators, 1  │                    │ 2     │
│                    │        │ booted            │                    │       │
│ ios.pod            │ ok     │ CocoaPods 1.16.2  │                    │ 2     │
│ ios.devicectl      │ ok     │ devicectl 506.6   │                    │ 2     │
│ conflict.emulator… │ warn   │ 1 Android         │ expect high        │ 1     │
│                    │        │ emulator(s) and 1 │ RAM/CPU use;       │       │
│                    │        │ iOS simulator(s)  │ flutter-qa never   │       │
│                    │        │ are running at    │ stops either one   │       │
│                    │        │ the same time     │ for you            │       │
└────────────────────┴────────┴───────────────────┴────────────────────┴───────┘
19 ok, 2 warn, 1 info. Android Phase 1 requirements met (* = required)
EXIT=0
```

### doctor without adb/emulator (ANDROID_HOME points to an empty dir; nothing on the machine was changed)

```text
$ mkdir -p /tmp/fqa-empty-sdk && ANDROID_HOME=/tmp/fqa-empty-sdk uv run flutter-qa doctor
                               flutter-qa doctor                                
┏━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┳━━━━━━━┓
┃ check              ┃ status ┃ detail             ┃ fix               ┃ phase ┃
┡━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━╇━━━━━━━┩
│ system.os          │ ok     │ Darwin 25.6.0      │                   │ 1     │
│ system.arch        │ ok     │ x86_64             │                   │ 1     │
│ system.ram         │ ok     │ 16 GB RAM          │                   │ 1     │
│ system.disk *      │ ok     │ 105 GB free in     │                   │ 1     │
│                    │        │ home               │                   │       │
│ toolchain.python * │ ok     │ Python 3.12.16     │                   │ 1     │
│ toolchain.flutter  │ ok     │ Flutter 3.41.2     │                   │ 1     │
│                    │        │ (channel stable)   │                   │       │
│ toolchain.dart     │ ok     │ Dart 3.11.0        │                   │ 1     │
│ android.sdk *      │ ok     │ Android SDK found  │                   │ 1     │
│                    │        │ via $ANDROID_HOME  │                   │       │
│                    │        │ (value not         │                   │       │
│                    │        │ printed)           │                   │       │
│ android.adb *      │ fail   │ adb not found in   │ sdkmanager        │ 1     │
│                    │        │ the SDK            │ 'platform-tools'  │       │
│ android.emulator * │ fail   │ emulator not found │ sdkmanager        │ 1     │
│                    │        │ in the SDK         │ 'emulator'        │       │
│ android.avdmanager │ warn   │ avdmanager not     │ sdkmanager        │ 1     │
│                    │        │ found in the SDK   │ 'cmdline-tools;l… │       │
│ android.sdkmanager │ warn   │ sdkmanager not     │ sdkmanager        │ 1     │
│                    │        │ found in the SDK   │ 'cmdline-tools;l… │       │
│ java               │ ok     │ Java 17            │                   │ 1     │
│ maestro            │ warn   │ maestro 2.14.0     │                   │ 2     │
│                    │        │ (used from Phase   │                   │       │
│                    │        │ 2)                 │                   │       │
│ ios.xcodebuild     │ ok     │ Xcode 26.2 Build   │                   │ 2     │
│                    │        │ version 17C52      │                   │       │
│ ios.simctl         │ ok     │ 16 simulators, 1   │                   │ 2     │
│                    │        │ booted             │                   │       │
│ ios.pod            │ ok     │ CocoaPods 1.16.2   │                   │ 2     │
│ ios.devicectl      │ ok     │ devicectl 506.6    │                   │ 2     │
└────────────────────┴────────┴────────────────────┴───────────────────┴───────┘
13 ok, 3 warn, 2 fail. required checks failed (* = required)
EXIT=1
```

### boot

qa_small was booted earlier in this session with `uv run flutter-qa device boot --avd qa_small --headless`
(the boot output was not saved). The registry entry is shown by `device list` below ("booted by flutter-qa: yes").

### device list

```text
$ uv run flutter-qa device list
                   Android devices (adb)                    
┏━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━┓
┃ serial        ┃ state  ┃ avd      ┃ booted by flutter-qa ┃
┡━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━┩
│ emulator-5554 │ device │ qa_small │ yes                  │
└───────────────┴────────┴──────────┴──────────────────────┘
AVDs: Pixel_9, flutter_emulator, qa_small
iOS simulators booted (list only): iPhone 14 Pro Max (iOS-26-2)
EXIT=0
```

### clean run on the fixture APK

```text
$ uv run flutter-qa test --apk examples/fixture_app/build/app/outputs/flutter-apk/app-debug.apk --package dev.flutterqa.fixture --device emulator-5554
run 20261227-103411-fixture on emulator-5554
        passed  SMK-01   Device ready: emulator-5554 ready
        passed  SMK-02   Install APK: Success
        passed  SMK-03   Launch app: Events injected: 1
        passed  SMK-04   App in foreground within 20 s: foreground after 0.9 s
        passed  SMK-05   UI idle (2 equal screenshots, max 15 s): idle after 4.4
s
        passed  SMK-06   Screenshot captured: 720x1280 PNG
        passed  SMK-07   UI hierarchy captured: 30 nodes (attempt 2)
        passed  SMK-08   10 s log soak: 85 log lines
        passed  SMK-09   No fatal exception (FATAL EXCEPTION): no match
        passed  SMK-10   No ANR (Application Not Responding): no match
        passed  SMK-11   No RenderFlex overflow: no match
        passed  SMK-12   No Flutter framework exception (EXCEPTION CAUGHT BY): 
no match
verdict: PASSED  run dir: .flutter-qa/runs/20261227-103411-fixture
EXIT=0
```

### crash run

```text
$ uv run flutter-qa test ... --action long-press:appbar_title
run 20261227-103446-fixture on emulator-5554
        passed  SMK-01   Device ready: emulator-5554 ready
        passed  SMK-02   Install APK: Success
        passed  SMK-03   Launch app: Events injected: 1
        passed  SMK-04   App in foreground within 20 s: foreground after 0.8 s
        passed  SMK-05   UI idle (2 equal screenshots, max 15 s): idle after 4.5
s
        passed  SMK-06   Screenshot captured: 720x1280 PNG
        passed  SMK-07   UI hierarchy captured: 30 nodes (attempt 2)
        passed  SMK-A01  long-press 'appbar_title': long-press sent at (202,192)
        passed  SMK-08   10 s log soak: 111 log lines
        failed  SMK-09   No fatal exception (FATAL EXCEPTION): 1 match(es): 
FATAL EXCEPTION: main | Process: dev.flutterqa.fixture, PID: 12532
        passed  SMK-10   No ANR (Application Not Responding): no match
        passed  SMK-11   No RenderFlex overflow: no match
        passed  SMK-12   No Flutter framework exception (EXCEPTION CAUGHT BY): 
no match
  CRITICAL QA-20261227-103446-fixture-001 crash: FATAL EXCEPTION: main | 
Process: dev.flutterqa.fixture, PID: 12532
verdict: FAILED  run dir: .flutter-qa/runs/20261227-103446-fixture
EXIT=1
```

### overflow run (qa_small, 360 dp)

```text
$ uv run flutter-qa test ... --action tap:open_overflow
run 20261227-103535-fixture on emulator-5554
        passed  SMK-01   Device ready: emulator-5554 ready
        passed  SMK-02   Install APK: Success
        passed  SMK-03   Launch app: Events injected: 1
        passed  SMK-04   App in foreground within 20 s: foreground after 0.8 s
        passed  SMK-05   UI idle (2 equal screenshots, max 15 s): idle after 4.1
s
        passed  SMK-06   Screenshot captured: 720x1280 PNG
        passed  SMK-07   UI hierarchy captured: 30 nodes (attempt 2)
        passed  SMK-A01  tap 'open_overflow': tap sent at (360,320)
        passed  SMK-08   10 s log soak: 108 log lines
        passed  SMK-09   No fatal exception (FATAL EXCEPTION): no match
        passed  SMK-10   No ANR (Application Not Responding): no match
        failed  SMK-11   No RenderFlex overflow: 1 match(es): A RenderFlex 
overflowed by 40 pixels on the right.
        passed  SMK-12   No Flutter framework exception (EXCEPTION CAUGHT BY): 
no match
    MEDIUM QA-20261227-103535-fixture-001 layout-overflow: A RenderFlex 
overflowed by 40 pixels on the right.
verdict: FAILED  run dir: .flutter-qa/runs/20261227-103535-fixture
EXIT=1
```

### --reset (a marker file in the app's data is gone afterwards; profileInstalled is recreated by the app on launch)

```text
$ run-as touch files/flutter-qa-marker; uv run flutter-qa test ... --reset; run-as ls files
before: flutter-qa-marker
profileInstalled
run 20261227-103615-fixture on emulator-5554
        passed  SMK-01   Device ready: emulator-5554 ready
        passed  SMK-02   Install APK: Success
        passed  SMK-02R  Reset app data (pm clear): Success
        passed  SMK-03   Launch app: Events injected: 1
        passed  SMK-04   App in foreground within 20 s: foreground after 1.0 s
        passed  SMK-05   UI idle (2 equal screenshots, max 15 s): idle after 3.9
s
        passed  SMK-06   Screenshot captured: 720x1280 PNG
        passed  SMK-07   UI hierarchy captured: 30 nodes (attempt 2)
        passed  SMK-08   10 s log soak: 68 log lines
        passed  SMK-09   No fatal exception (FATAL EXCEPTION): no match
        passed  SMK-10   No ANR (Application Not Responding): no match
        passed  SMK-11   No RenderFlex overflow: no match
        passed  SMK-12   No Flutter framework exception (EXCEPTION CAUGHT BY): 
no match
verdict: PASSED  run dir: .flutter-qa/runs/20261227-103615-fixture
EXIT=0
after: profileInstalled
```

### no device

```text
$ uv run flutter-qa test ... --device emulator-5998
run 20261227-103703-fixture on no device
       blocked  SMK-01   Device ready: device emulator-5998 is not connected
       blocked  SMK-02   Install APK: device emulator-5998 is not connected
       blocked  SMK-03   Launch app: device emulator-5998 is not connected
       blocked  SMK-04   App in foreground within 20 s: device emulator-5998 is 
not connected
       blocked  SMK-05   UI idle (2 equal screenshots, max 15 s): device 
emulator-5998 is not connected
       blocked  SMK-06   Screenshot captured: device emulator-5998 is not 
connected
       blocked  SMK-07   UI hierarchy captured: device emulator-5998 is not 
connected
       blocked  SMK-08   10 s log soak: device emulator-5998 is not connected
       blocked  SMK-09   No fatal exception (FATAL EXCEPTION): device 
emulator-5998 is not connected
       blocked  SMK-10   No ANR (Application Not Responding): device 
emulator-5998 is not connected
       blocked  SMK-11   No RenderFlex overflow: device emulator-5998 is not 
connected
       blocked  SMK-12   No Flutter framework exception (EXCEPTION CAUGHT BY): 
device emulator-5998 is not connected
verdict: BLOCKED  run dir: .flutter-qa/runs/20261227-103703-fixture
EXIT=2
```

### clean (only run dirs; keep-me-not-a-run and the registry survive)

```text
$ mkdir .flutter-qa/runs/keep-me-not-a-run; flutter-qa clean --older-than 7d --dry-run; flutter-qa clean --older-than 20m; ls -a .flutter-qa/runs
would delete 0 run dir(s) older than 7d under .flutter-qa/runs
EXIT=0
deleted .flutter-qa/runs/20261227-094606-fixture
deleted .flutter-qa/runs/20261227-094803-fixture
deleted .flutter-qa/runs/20261227-095012-fixture
deleted .flutter-qa/runs/20261227-095818-fixture
deleted .flutter-qa/runs/20261227-095907-fixture
deleted 5 run dir(s) older than 20m under .flutter-qa/runs
EXIT=0
.
..
.self-booted.json
emulator-qa_small.log
keep-me-not-a-run
```

### shutdown (only the self-booted qa_small; the iOS simulator stays booted)

```text
$ uv run flutter-qa device shutdown --self-booted; uv run flutter-qa device list
sent 'emu kill' to emulator-5554 (qa_small)
EXIT=0
```

```text
             Android devices (adb)             
┏━━━━━━━━┳━━━━━━━┳━━━━━┳━━━━━━━━━━━━━━━━━━━━━━┓
┃ serial ┃ state ┃ avd ┃ booted by flutter-qa ┃
┡━━━━━━━━╇━━━━━━━╇━━━━━╇━━━━━━━━━━━━━━━━━━━━━━┩
│ (none) │       │     │                      │
└────────┴───────┴─────┴──────────────────────┘
AVDs: Pixel_9, flutter_emulator, qa_small
iOS simulators booted (list only): iPhone 14 Pro Max (iOS-26-2)
EXIT=0
```

### shutdown refuses a serial that is not in the registry

```text
$ uv run flutter-qa device shutdown --self-booted --device emulator-5554
refused: emulator-5554 was not booted by flutter-qa; refusing to shut it down
EXIT=1
```


## Limitations

- Android only. iOS is reported by the doctor and nothing more.
- Framework errors need the structuredErrors=false build (see above). Overflow detection works on debug builds only.
- Hierarchy dumps often succeed only on attempt 2 right after launch (uiautomator "could not get idle state"
  or no root yet); the retry handles this. Semantics bounds are clipped to the screen, so an overflow is not
  visible in the XML.
- The idle check compares PNG hashes. Apps with endless animations fail SMK-05.
- `--action` is a minimal Phase 1 hook (tap or long-press a node by text, label or resource-id). Scenarios come in Phase 2.
- With a wrong apk package, `test` refuses before touching the device (aapt2 from build-tools). If aapt2 is missing the
  check is skipped.
- Windows: CI covers lint, types and unit tests only. No emulator run on Windows has been done.
- Spawning the emulator is the one subprocess without its own timeout. It is bounded by the 240 s boot wait and
  terminated if it never appears.

## V1 close (2026-12-27): Unhandled Exception + seeded crash from an explicit step

Per PLAN_v2.md ("Close V1 only"). Two gaps were fixed; V2 was not started.
All outputs below are real runs on Amr's Mac on 2026-12-27, 15:11–15:55 Cairo (UTC+2; run ids are UTC).
Free disk before the build was 110 GB (`df -g ~`: 465 total, 328 used, 110 avail), above the 30 GB minimum.
qa_small was booted by flutter-qa (`device boot --avd qa_small --headless` → emulator-5554, self-booted) and shut
down at the end with `device shutdown --self-booted`. The iPhone 14 Pro Max simulator stayed booted, and Pixel_9 and
flutter_emulator were not used. The fixture APK was rebuilt with
`flutter build apk --debug --dart-define=flutter.inspector.structuredErrors=false`.

### Gap 1: "Unhandled Exception" (SMK-13)

- A new scan rule: `unhandled_exception` → **SMK-13** "No unhandled Dart exception (Unhandled Exception)", HIGH,
  category `dart-unhandled-exception`, confidence 0.95.
  - It matches the engine line `E flutter : [ERROR:flutter/runtime/dart_vm_initializer.cc(40)] Unhandled Exception: <msg>`.
  - The finding's logs are that line plus the Dart stack after it (`#0 ...`, `<asynchronous suspension>`). Up to 5
    message lines before the first frame are kept.
- One event, one finding: if an SMK-12 match (`EXCEPTION CAUGHT BY` / `Another exception was thrown`) carries the
  same error text as an Unhandled Exception, only the SMK-13 finding is kept.
- The process stays alive, so SMK-09 stays PASSED. The verdict is FAILED, exit 1 (not BLOCKED).
- The engine prints this line whatever `structuredErrors` is set to. It does not depend on the build flag.
- Fixture: a new tile with `Semantics(identifier: 'throw_unhandled')`. Its onTap calls the un-awaited
  `_seededUnhandled()`, which throws `StateError('seeded unhandled exception')`. The crash and overflow bugs are
  unchanged.
- Unit fixture `tests/fixtures/logcat/unhandled_run.txt` is the real logcat of run 20261227-133604-fixture. It has no
  personal paths.

### Gap 2: the seeded crash comes from an explicit step and shows as FAIL

- Configs can now declare a minimal `steps:` list, with the same semantics as `--action`:
  - Only two kinds: `- tap: <selector>` and `- long-press: <selector>`. It is not a flow language.
  - Anything else is rejected: a step with 0 or 2 keys, an unknown kind, an empty selector, or a non-string value.
  - Config steps run first, then any `--action` options.
- The step case `SMK-A01` comes before SMK-08 and the scan cases. The crash finding's `steps` list ends with
  `long-press 'appbar_title'`.
- New examples: `examples/configs/seeded-crash.yaml` (`- long-press: appbar_title`) and
  `examples/configs/seeded-unhandled.yaml` (`- tap: throw_unhandled`).

### Run 1: clean run (all PASSED)

```text
$ uv run flutter-qa test --apk examples/fixture_app/build/app/outputs/flutter-apk/app-debug.apk --package dev.flutterqa.fixture --device emulator-5554
run 20261227-134421-fixture on emulator-5554
        passed  SMK-01   Device ready: emulator-5554 ready
        passed  SMK-02   Install APK: Success
        passed  SMK-03   Launch app: Events injected: 1
        passed  SMK-04   App in foreground within 20 s: foreground after 3.3 s
        passed  SMK-05   UI idle (2 equal screenshots, max 15 s): idle after 
17.0 s
        passed  SMK-06   Screenshot captured: 720x1280 PNG
        passed  SMK-07   UI hierarchy captured: 30 nodes (attempt 3)
        passed  SMK-08   10 s log soak: 81 log lines
        passed  SMK-09   No fatal exception (FATAL EXCEPTION): no match
        passed  SMK-10   No ANR (Application Not Responding): no match
        passed  SMK-11   No RenderFlex overflow: no match
        passed  SMK-12   No Flutter framework exception (EXCEPTION CAUGHT BY): 
no match
        passed  SMK-13   No unhandled Dart exception (Unhandled Exception): no 
match
verdict: PASSED  run dir: .flutter-qa/runs/20261227-134421-fixture
EXIT=0
```

### Run 2: seeded crash from the config step (SMK-A01 PASSED, SMK-09 FAILED CRITICAL, exit 1)

Run dir `.flutter-qa/runs/20261227-133444-fixture`.

```text
$ uv run flutter-qa test --config examples/configs/seeded-crash.yaml --device emulator-5554
run 20261227-133444-fixture on emulator-5554
        passed  SMK-01   Device ready: emulator-5554 ready
        passed  SMK-02   Install APK: Success
        passed  SMK-03   Launch app: Events injected: 1
        passed  SMK-04   App in foreground within 20 s: foreground after 2.5 s
        passed  SMK-05   UI idle (2 equal screenshots, max 15 s): idle after 9.5
s
        passed  SMK-06   Screenshot captured: 720x1280 PNG
        passed  SMK-07   UI hierarchy captured: 4 nodes (attempt 2)
        passed  SMK-A01  long-press 'appbar_title': long-press sent at (202,192)
        passed  SMK-08   10 s log soak: 120 log lines
        failed  SMK-09   No fatal exception (FATAL EXCEPTION): 1 match(es): 
FATAL EXCEPTION: main | Process: dev.flutterqa.fixture, PID: 7157
        passed  SMK-10   No ANR (Application Not Responding): no match
        passed  SMK-11   No RenderFlex overflow: no match
        passed  SMK-12   No Flutter framework exception (EXCEPTION CAUGHT BY): 
no match
        passed  SMK-13   No unhandled Dart exception (Unhandled Exception): no 
match
  CRITICAL QA-20261227-133444-fixture-001 crash: FATAL EXCEPTION: main | 
Process: dev.flutterqa.fixture, PID: 7157
verdict: FAILED  run dir: .flutter-qa/runs/20261227-133444-fixture
EXIT=1
```

### Run 3: seeded unhandled exception (SMK-13 FAILED HIGH, exit 1)

Run dir `.flutter-qa/runs/20261227-133604-fixture`.

```text
$ uv run flutter-qa test --config examples/configs/seeded-unhandled.yaml --device emulator-5554
run 20261227-133604-fixture on emulator-5554
        passed  SMK-01   Device ready: emulator-5554 ready
        passed  SMK-02   Install APK: Success
        passed  SMK-03   Launch app: Events injected: 1
        passed  SMK-04   App in foreground within 20 s: foreground after 3.3 s
        passed  SMK-05   UI idle (2 equal screenshots, max 15 s): idle after 7.6
s
        passed  SMK-06   Screenshot captured: 720x1280 PNG
        passed  SMK-07   UI hierarchy captured: 30 nodes (attempt 3)
        passed  SMK-A01  tap 'throw_unhandled': tap sent at (360,472)
        passed  SMK-08   10 s log soak: 101 log lines
        passed  SMK-09   No fatal exception (FATAL EXCEPTION): no match
        passed  SMK-10   No ANR (Application Not Responding): no match
        passed  SMK-11   No RenderFlex overflow: no match
        passed  SMK-12   No Flutter framework exception (EXCEPTION CAUGHT BY): 
no match
        failed  SMK-13   No unhandled Dart exception (Unhandled Exception): 1 
match(es): Unhandled Exception: Bad state: seeded unhandled exception
      HIGH QA-20261227-133604-fixture-001 dart-unhandled-exception: Unhandled 
Exception: Bad state: seeded unhandled exception
verdict: FAILED  run dir: .flutter-qa/runs/20261227-133604-fixture
EXIT=1
```

### report.md of run 2 (the APK path is shortened to `<repo>/` here)

````markdown
# flutter-qa report: fixture

## Summary

| | |
|---|---|
| Verdict | **FAILED** |
| Run | `20261227-133444-fixture` |
| Cases | 14 total: 13 passed, 1 failed, 0 blocked, 0 not executed, 0 error |
| Findings | 1, 1 CRITICAL |
| Started (UTC) | 2026-12-27 13:34:44 |
| Finished (UTC) | 2026-12-27 13:36:01 |

## App / Environment / Device

- **App:** fixture (`dev.flutterqa.fixture`), APK `<repo>/examples/fixture_app/build/app/outputs/flutter-apk/app-debug.apk`
- **Environment:** local
- **Device:** qa_small (sdk_gphone64_x86_64), `emulator-5554`, Android 16 (API 36), 720x1280 px @ 320 dpi (360.0 dp wide), booted by flutter-qa

## Cases

| ID | Case | Status | Actual / reason |
|---|---|---|---|
| SMK-01 | Device ready | PASSED | emulator-5554 ready |
| SMK-02 | Install APK | PASSED | Success |
| SMK-03 | Launch app | PASSED | Events injected: 1 |
| SMK-04 | App in foreground within 20 s | PASSED | foreground after 2.5 s |
| SMK-05 | UI idle (2 equal screenshots, max 15 s) | PASSED | idle after 9.5 s |
| SMK-06 | Screenshot captured | PASSED | 720x1280 PNG |
| SMK-07 | UI hierarchy captured | PASSED | 4 nodes (attempt 2) |
| SMK-A01 | long-press 'appbar_title' | PASSED | long-press sent at (202,192) |
| SMK-08 | 10 s log soak | PASSED | 120 log lines |
| SMK-09 | No fatal exception (FATAL EXCEPTION) | FAILED | 1 match(es): FATAL EXCEPTION: main \| Process: dev.flutterqa.fixture, PID: 7157 |
| SMK-10 | No ANR (Application Not Responding) | PASSED | no match |
| SMK-11 | No RenderFlex overflow | PASSED | no match |
| SMK-12 | No Flutter framework exception (EXCEPTION CAUGHT BY) | PASSED | no match |
| SMK-13 | No unhandled Dart exception (Unhandled Exception) | PASSED | no match |

## Findings

### QA-20261227-133444-fixture-001 [CRITICAL] crash

- **Kind:** CONFIRMED_DEFECT (confidence 0.98, source: logcat-scanner)
- **Screen:** after long-press 'appbar_title'
- **Screenshot:** `screens/002.png`
- **Expected:** The app runs without an uncaught exception (no 'FATAL EXCEPTION' in logcat).
- **Actual:** FATAL EXCEPTION: main | Process: dev.flutterqa.fixture, PID: 7157
- **Steps:** Install app-debug.apk → Launch app → long-press 'appbar_title'
- **Suggested fix:** Read the stack trace below; catch the exception or fix its cause (native/platform-channel code).
- **Evidence:** logs/logcat.txt line 65, screens/002.png

```text
12-27 15:35:39.379  7157  7157 E AndroidRuntime: FATAL EXCEPTION: main
12-27 15:35:39.379  7157  7157 E AndroidRuntime: Process: dev.flutterqa.fixture, PID: 7157
12-27 15:35:39.379  7157  7157 E AndroidRuntime: java.lang.IllegalStateException: flutter-qa fixture: planted crash from the platform channel
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at dev.flutterqa.fixture.MainActivity.configureFlutterEngine$lambda$0$0(MainActivity.kt:21)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at dev.flutterqa.fixture.MainActivity.$r8$lambda$b906rmetVI9SpQfygOHiLxZ0CjM(Unknown Source:0)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at dev.flutterqa.fixture.MainActivity$ExternalSyntheticLambda0.run(D8$SyntheticClass:0)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.os.Handler.handleCallback(Handler.java:995)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.os.Handler.dispatchMessage(Handler.java:103)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.os.Looper.loopOnce(Looper.java:248)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.os.Looper.loop(Looper.java:338)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.app.ActivityThread.main(ActivityThread.java:9067)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at java.lang.reflect.Method.invoke(Native Method)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at com.android.internal.os.RuntimeInit$MethodAndArgsCaller.run(RuntimeInit.java:593)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at com.android.internal.os.ZygoteInit.main(ZygoteInit.java:932)
12-27 15:35:39.601  7157  7157 I Process : Sending signal. PID: 7157 SIG: 9
```

## Evidence

- **SMK-01** Device ready: adb get-state=device; sys.boot_completed=1; qa_small (sdk_gphone64_x86_64), Android 16 (API 36), 720x1280 px @ 320 dpi
- **SMK-02** Install APK: adb install -r -t app-debug.apk: Success
- **SMK-03** Launch app: monkey -p dev.flutterqa.fixture: Events injected: 1
- **SMK-04** App in foreground within 20 s: ResumedActivity: ActivityRecord{246489977 u0 dev.flutterqa.fixture/.MainActivity t33}; after 2.5 s; pid 7157
- **SMK-05** UI idle (2 equal screenshots, max 15 s): 2 consecutive identical screenshots (sha256 23f873f8bbb0) after 2 captures
- **SMK-06** Screenshot captured: screens/001.png; 720x1280 PNG
- **SMK-07** UI hierarchy captured: hierarchy/001.xml; 4 nodes, 0 clickable, 1 with resource-id; semantics coverage 0/0 (n/a)
- **SMK-A01** long-press 'appbar_title': long-press at (202,192) on android.view.View id='appbar_title' label='Flutter QA Fixture'; screens/002.png; hierarchy/002.xml
- **SMK-08** 10 s log soak: logs/logcat.txt; 120 lines after a 10 s soak (app pid 7157)
- **SMK-09** No fatal exception (FATAL EXCEPTION): logs/logcat.txt line 65; QA-20261227-133444-fixture-001
- **SMK-10** No ANR (Application Not Responding): scanned 120 lines of logs/logcat.txt: 0 matches for 'ANR in <package>'
- **SMK-11** No RenderFlex overflow: scanned 120 lines of logs/logcat.txt: 0 matches for 'A RenderFlex overflowed'
- **SMK-12** No Flutter framework exception (EXCEPTION CAUGHT BY): scanned 120 lines of logs/logcat.txt: 0 matches for 'EXCEPTION CAUGHT BY'
- **SMK-13** No unhandled Dart exception (Unhandled Exception): scanned 120 lines of logs/logcat.txt: 0 matches for 'Unhandled Exception'

Artifacts in `.flutter-qa/runs/20261227-133444-fixture`:
- `hierarchy/001.xml`
- `hierarchy/002.xml`
- `logs/logcat.txt`
- `report.json`
- `report.md`
- `run.json`
- `screens/001.png`
- `screens/002.png`
- `steps.jsonl`

### Notes
- UI hierarchy has no text/labels: the Flutter semantics tree may not be exposed to uiautomator.
- Debug build detected. Flutter framework errors (RenderFlex overflow, EXCEPTION CAUGHT BY) reach logcat only if the APK was built with --dart-define=flutter.inspector.structuredErrors=false; otherwise debug builds send them to the VM service and this scan cannot see them.

## Log excerpt (redacted)

```text
12-27 15:35:39.379  7157  7157 E AndroidRuntime: FATAL EXCEPTION: main
12-27 15:35:39.379  7157  7157 E AndroidRuntime: Process: dev.flutterqa.fixture, PID: 7157
12-27 15:35:39.379  7157  7157 E AndroidRuntime: java.lang.IllegalStateException: flutter-qa fixture: planted crash from the platform channel
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at dev.flutterqa.fixture.MainActivity.configureFlutterEngine$lambda$0$0(MainActivity.kt:21)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at dev.flutterqa.fixture.MainActivity.$r8$lambda$b906rmetVI9SpQfygOHiLxZ0CjM(Unknown Source:0)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at dev.flutterqa.fixture.MainActivity$ExternalSyntheticLambda0.run(D8$SyntheticClass:0)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.os.Handler.handleCallback(Handler.java:995)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.os.Handler.dispatchMessage(Handler.java:103)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.os.Looper.loopOnce(Looper.java:248)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.os.Looper.loop(Looper.java:338)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at android.app.ActivityThread.main(ActivityThread.java:9067)
12-27 15:35:39.379  7157  7157 E AndroidRuntime: 	at java.lang.reflect.Method.invoke(Native Method)
```
````

### report.md of run 3 (the APK path is shortened to `<repo>/` here)

````markdown
# flutter-qa report: fixture

## Summary

| | |
|---|---|
| Verdict | **FAILED** |
| Run | `20261227-133604-fixture` |
| Cases | 14 total: 13 passed, 1 failed, 0 blocked, 0 not executed, 0 error |
| Findings | 1, 1 HIGH |
| Semantics coverage | 9/9 clickable nodes labeled (100%) |
| Started (UTC) | 2026-12-27 13:36:04 |
| Finished (UTC) | 2026-12-27 13:37:34 |

## App / Environment / Device

- **App:** fixture (`dev.flutterqa.fixture`), APK `<repo>/examples/fixture_app/build/app/outputs/flutter-apk/app-debug.apk`
- **Environment:** local
- **Device:** qa_small (sdk_gphone64_x86_64), `emulator-5554`, Android 16 (API 36), 720x1280 px @ 320 dpi (360.0 dp wide), booted by flutter-qa

## Cases

| ID | Case | Status | Actual / reason |
|---|---|---|---|
| SMK-01 | Device ready | PASSED | emulator-5554 ready |
| SMK-02 | Install APK | PASSED | Success |
| SMK-03 | Launch app | PASSED | Events injected: 1 |
| SMK-04 | App in foreground within 20 s | PASSED | foreground after 3.3 s |
| SMK-05 | UI idle (2 equal screenshots, max 15 s) | PASSED | idle after 7.6 s |
| SMK-06 | Screenshot captured | PASSED | 720x1280 PNG |
| SMK-07 | UI hierarchy captured | PASSED | 30 nodes (attempt 3) |
| SMK-A01 | tap 'throw_unhandled' | PASSED | tap sent at (360,472) |
| SMK-08 | 10 s log soak | PASSED | 101 log lines |
| SMK-09 | No fatal exception (FATAL EXCEPTION) | PASSED | no match |
| SMK-10 | No ANR (Application Not Responding) | PASSED | no match |
| SMK-11 | No RenderFlex overflow | PASSED | no match |
| SMK-12 | No Flutter framework exception (EXCEPTION CAUGHT BY) | PASSED | no match |
| SMK-13 | No unhandled Dart exception (Unhandled Exception) | FAILED | 1 match(es): Unhandled Exception: Bad state: seeded unhandled exception |

## Findings

### QA-20261227-133604-fixture-001 [HIGH] dart-unhandled-exception

- **Kind:** CONFIRMED_DEFECT (confidence 0.95, source: logcat-scanner)
- **Screen:** after tap 'throw_unhandled'
- **Screenshot:** `screens/002.png`
- **Expected:** No uncaught Dart error reaches the engine (no 'Unhandled Exception' in logcat).
- **Actual:** Unhandled Exception: Bad state: seeded unhandled exception
- **Steps:** Install app-debug.apk → Launch app → tap 'throw_unhandled'
- **Suggested fix:** Await the Future or handle its error (try/catch, catchError, PlatformDispatcher.onError) in the async code shown in the stack trace below.
- **Evidence:** logs/logcat.txt line 65, screens/002.png

```text
12-27 15:37:13.784  7399  7399 E flutter : [ERROR:flutter/runtime/dart_vm_initializer.cc(40)] Unhandled Exception: Bad state: seeded unhandled exception
12-27 15:37:13.784  7399  7399 E flutter : #0      HomeScreen._seededUnhandled (package:fixture/main.dart:53:5)
12-27 15:37:13.784  7399  7399 E flutter : <asynchronous suspension>
```

## Evidence

- **SMK-01** Device ready: adb get-state=device; sys.boot_completed=1; qa_small (sdk_gphone64_x86_64), Android 16 (API 36), 720x1280 px @ 320 dpi
- **SMK-02** Install APK: adb install -r -t app-debug.apk: Success
- **SMK-03** Launch app: monkey -p dev.flutterqa.fixture: Events injected: 1
- **SMK-04** App in foreground within 20 s: ResumedActivity: ActivityRecord{235028935 u0 dev.flutterqa.fixture/.MainActivity t34}; after 3.3 s; pid 7399
- **SMK-05** UI idle (2 equal screenshots, max 15 s): 2 consecutive identical screenshots (sha256 7796eeadd2b9) after 2 captures
- **SMK-06** Screenshot captured: screens/001.png; 720x1280 PNG
- **SMK-07** UI hierarchy captured: hierarchy/001.xml; 30 nodes, 8 clickable, 11 with resource-id; semantics coverage 9/9 (100%)
- **SMK-A01** tap 'throw_unhandled': tap at (360,472) on android.widget.Button id='throw_unhandled' label='Throw unhandled
Un-awaited async error (Unhandled Exception)'; screens/002.png; hierarchy/002.xml
- **SMK-08** 10 s log soak: logs/logcat.txt; 101 lines after a 10 s soak (app pid 7399)
- **SMK-09** No fatal exception (FATAL EXCEPTION): scanned 101 lines of logs/logcat.txt: 0 matches for 'FATAL EXCEPTION'
- **SMK-10** No ANR (Application Not Responding): scanned 101 lines of logs/logcat.txt: 0 matches for 'ANR in <package>'
- **SMK-11** No RenderFlex overflow: scanned 101 lines of logs/logcat.txt: 0 matches for 'A RenderFlex overflowed'
- **SMK-12** No Flutter framework exception (EXCEPTION CAUGHT BY): scanned 101 lines of logs/logcat.txt: 0 matches for 'EXCEPTION CAUGHT BY'
- **SMK-13** No unhandled Dart exception (Unhandled Exception): logs/logcat.txt line 65; QA-20261227-133604-fixture-001

Artifacts in `.flutter-qa/runs/20261227-133604-fixture`:
- `hierarchy/001.xml`
- `hierarchy/002.xml`
- `logs/logcat.txt`
- `report.json`
- `report.md`
- `run.json`
- `screens/001.png`
- `screens/002.png`
- `steps.jsonl`

### Notes
- Debug build detected. Flutter framework errors (RenderFlex overflow, EXCEPTION CAUGHT BY) reach logcat only if the APK was built with --dart-define=flutter.inspector.structuredErrors=false; otherwise debug builds send them to the VM service and this scan cannot see them.

## Log excerpt (redacted)

```text
12-27 15:37:13.784  7399  7399 E flutter : [ERROR:flutter/runtime/dart_vm_initializer.cc(40)] Unhandled Exception: Bad state: seeded unhandled exception
12-27 15:37:13.784  7399  7399 E flutter : #0      HomeScreen._seededUnhandled (package:fixture/main.dart:53:5)
12-27 15:37:13.784  7399  7399 E flutter : <asynchronous suspension>
```
````

### Tests and checks

```text
$ uv run ruff check . && uv run ruff format --check .
All checks passed!
55 files already formatted
$ uv run mypy src
Success: no issues found in 27 source files
$ uv run pytest -m "not device" --cov=flutter_qa
TOTAL                                  2214    187    566     41    91%
==================================================== 136 passed, 7 deselected in 13.73s ====================================================
EXIT=0
$ QA_TEST_SERIAL=emulator-5554 uv run pytest -m device -v
tests/integration/test_android_smoke.py::test_smoke_all_passed_with_artifacts PASSED
tests/integration/test_android_smoke.py::test_crash_is_failed_critical PASSED
tests/integration/test_android_smoke.py::test_overflow_on_qa_small PASSED
tests/integration/test_android_smoke.py::test_reset_clears_app_data PASSED
tests/integration/test_android_smoke.py::test_no_device_is_blocked_exit_2 PASSED
tests/integration/test_android_smoke.py::test_seeded_crash_via_config_step PASSED
tests/integration/test_android_smoke.py::test_seeded_unhandled_via_config_step PASSED
7 passed, 136 deselected in 313.81s (0:05:13)
EXIT=0
```

Coverage: scanners.py 100%, config/schema.py 99%, engines/smoke.py 85%, total 91%.

```text
$ uv run flutter-qa device shutdown --self-booted; uv run flutter-qa device list
sent 'emu kill' to emulator-5554 (qa_small)
EXIT=0
             Android devices (adb)             
┏━━━━━━━━┳━━━━━━━┳━━━━━┳━━━━━━━━━━━━━━━━━━━━━━┓
┃ serial ┃ state ┃ avd ┃ booted by flutter-qa ┃
┡━━━━━━━━╇━━━━━━━╇━━━━━╇━━━━━━━━━━━━━━━━━━━━━━┩
│ (none) │       │     │                      │
└────────┴───────┴─────┴──────────────────────┘
AVDs: Pixel_9, flutter_emulator, qa_small
iOS simulators booted (list only): iPhone 14 Pro Max (iOS-26-2)
```

### What happened on the way (honest notes)

- The first try at the 3 runs (15:21–15:29 Cairo) is not used:
  - The cold-booted emulator showed "System UI isn't responding" while a Gradle build was loading the Mac. The
    selectors were not found, so SMK-A01 FAILED.
  - The clean run also hit an SMK-05 idle timeout. The Mac's load average was about 78.
  - I dismissed the dialog with "Wait" on the self-booted emulator and re-ran.
- On the re-run, the clean run failed SMK-05 once more (only 2 screenshots in 15 s under load). It was re-run on its
  own and passed (run 20261227-134421-fixture, shown above).
- A `[Staging]BHStore` notification prompt appeared on qa_small. `app.ntsco.bhstore.staging` was installed on that
  emulator at 15:29 Cairo, outside flutter-qa. flutter-qa did not touch that app or its permission.
- The tool still does not detect a system dialog over the app. SMK-04 passed while the ANR dialog was on top. See the
  known issues below.

## Known issues (Phase 1.1, fix first in Phase 2)

Found in Staff Engineer's Phase 1 review (approved with nits). Not fixed in Phase 1.

- **(a) Logcat pid captured once.** `engines/smoke.py:164` and `devices/android.py:86-87` capture the app pid once, so
  if the process restarts, the new pid's lines are missed. Fix: refresh `pidof` at collect time and merge the
  per-pid dumps. Also scan the unfiltered crash buffer for Flutter errors.
- **(b) Shutdown doesn't verify the registry pid or start time.** `devices/android.py:263-266` checks only the
  serial and AVD name against the registry (`run/artifacts.py:122`). Fix: also check the recorded emulator pid and
  start time, and prune dead entries.
- **(c) Typer usage errors exit 2,** which collides with BLOCKED (2). Fix: map usage errors to 64.
- **(d) A secret key can hold a list or dict.** `config/schema.py:48` accepts a list/dict value under a secret-looking
  key. Fix: reject it like a literal string ("use *_env").
- **(e) Dashed phone numbers are not redacted** (`util/redact.py:33-37`). Fix: extend the phone pattern to
  dash/space separated numbers.
- **(f) Smaller items:**
  - redact the emulator log written by `spawn_daemon` (`util/proc.py:187`),
  - reject an empty `reporting.formats` list,
  - make run-dir names collision-safe (two runs in the same second).
- **(g) Foreground under a system dialog (V1 close).** SMK-04 passes when the app owns the resumed activity even if a
  system dialog ("System UI isn't responding", a permission prompt) covers it. Fix: report a BLOCKED/env note when
  the hierarchy root package is `android` or `permissioncontroller`.
- **(h) Report shows the absolute APK path** (`/Users/<name>/...`). Fix: show the path relative to the cwd or only the
  file name, so reports can be shared.
- **(i) A multi-line node label breaks the markdown evidence list** (a ListTile with title and subtitle). Fix: collapse
  newlines in evidence strings.

## Next phase (Phase 2, after review)

Maestro flows and scenarios, the iOS simulator (QA iPhone SE), more planted fixture bugs (sheet, dropdown, back
dead-end, RTL), and the VM-service error reader.
