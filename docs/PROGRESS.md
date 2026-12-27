# PROGRESS: Flutter AI QA Agent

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
