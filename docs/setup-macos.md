# Setup on macOS

Tested on an Intel MacBook Pro (macOS 26.6.2, 16 GB).

1. **uv + Python 3.12**
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh      # installs to ~/.local/bin
   export PATH="$HOME/.local/bin:$PATH"                # per session, or add to your shell rc
   uv python install 3.12
   ```
   Do not use the system `/usr/bin/python3` (3.9).
2. **Android SDK**: install Android Studio or the command-line tools. Default location
   `~/Library/Android/sdk`. flutter-qa looks in `ANDROID_HOME`, then `ANDROID_SDK_ROOT`,
   then that default path (never only PATH). Needed packages:
   `platform-tools`, `emulator`, `cmdline-tools;latest`, `build-tools;36.0.0` (aapt2, used to
   check an APK's package) and a system image, e.g.
   `system-images;android-36;google_apis_playstore;x86_64`.
3. **JDK 17** (`JAVA_HOME`) for the SDK tools and Gradle.
4. **Flutter** (3.41.2 here, via fvm) only to build apps / the fixture.
5. Create the test AVD: [android-emulator.md](android-emulator.md).
6. `uv sync --dev && uv run flutter-qa doctor`.

cmdline-tools 20.0 prints `Warning: ... SDK XML version 4` lines; flutter-qa ignores them.

iOS tools (Xcode, simctl, CocoaPods, devicectl) are only reported by the doctor in Phase 1.
