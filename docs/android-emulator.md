# The qa_small test emulator

flutter-qa's reference device is the AVD **qa_small**: 720x1280 px at 320 dpi = **360x640 dp**,
Android 16 (API 36), `google_apis_playstore`, x86_64, 2 GB RAM. 360 dp is narrow enough to expose
layouts that only fit on wider phones (the fixture's overflow row needs 400 dp).

## Create it

```bash
SDK=~/Library/Android/sdk
$SDK/cmdline-tools/latest/bin/sdkmanager "system-images;android-36;google_apis_playstore;x86_64"
echo no | $SDK/cmdline-tools/latest/bin/avdmanager create avd -n qa_small \
  -k "system-images;android-36;google_apis_playstore;x86_64" -d pixel_4a
```

Then set these in `~/.android/avd/qa_small.avd/config.ini`:

```ini
hw.lcd.width=720
hw.lcd.height=1280
hw.lcd.density=320
hw.ramSize=2G
hw.keyboard=no
```

## Boot / shut down with flutter-qa

```bash
uv run flutter-qa device boot --avd qa_small --headless   # records it as self-booted
uv run flutter-qa device list
uv run flutter-qa device shutdown --self-booted           # only what flutter-qa booted
```

Boot runs `emulator -avd qa_small -no-snapshot-save -no-boot-anim -gpu host -memory 2048 [-no-window]`
and waits up to 240 s for `sys.boot_completed=1`. If qa_small is already running, it is reused and
**not** recorded as self-booted, so flutter-qa will never shut it down.

Notes:
- Playstore images have no `adb root`; flutter-qa does not need it.
- Other AVDs on the machine (e.g. Pixel_9, flutter_emulator) are never touched unless you pass
  them explicitly.
- Shutdown double-checks that the serial still runs the AVD that was recorded (`adb emu avd name`),
  so a reused port can't make flutter-qa stop someone else's emulator.
