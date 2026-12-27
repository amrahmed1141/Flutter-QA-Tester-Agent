# flutter-qa fixture app

Planted bugs for testing flutter-qa (do not fix them):

| Bug | How to trigger | What flutter-qa sees |
|---|---|---|
| Native crash | long-press the AppBar title (`Semantics(identifier: 'appbar_title')`) → MethodChannel `dev.flutterqa.fixture/crash` → Kotlin throws on the main looper | `FATAL EXCEPTION: main` (AndroidRuntime) → CRITICAL |
| RenderFlex overflow | tap "Overflow demo" (`open_overflow`) | `A RenderFlex overflowed by 40 pixels on the right.` on 360 dp → MEDIUM |

The overflow row is 3 x 112 dp + 2 x 16 dp gaps = 368 dp inside 16 dp padding, so it overflows only
when the screen is narrower than 400 dp.

Build (the dart-define is required, see the main README):

```bash
flutter build apk --debug --dart-define=flutter.inspector.structuredErrors=false
```

Later phases add a bottom sheet, dropdown, back-navigation dead end and RTL bugs.
