# Setup on Windows

Phase 1 is Android only, and Windows is supported for Android runs. **Not yet verified on a real
Windows machine**: the CI workflow runs lint, types and unit tests on `windows-latest`, but no
emulator run has been done on Windows.

1. Install uv: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`,
   then `uv python install 3.12`.
2. Android SDK: Android Studio or command-line tools. Default location
   `%LOCALAPPDATA%\Android\Sdk`; flutter-qa looks in `ANDROID_HOME`, `ANDROID_SDK_ROOT`, then
   that path. Install `platform-tools`, `emulator`, `cmdline-tools;latest`, `build-tools` and an
   x86_64 system image.
3. Hardware acceleration: enable **Windows Hypervisor Platform** (WHPX) or install AEHD.
   `flutter-qa doctor` shows the result of `emulator -accel-check`.
4. JDK 17 and (optionally) Flutter.
5. `uv sync --dev` and `uv run flutter-qa doctor`. The doctor reports iOS as "unsupported" (info).
