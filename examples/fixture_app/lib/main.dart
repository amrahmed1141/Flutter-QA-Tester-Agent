// flutter-qa fixture app: a small Flutter app with PLANTED bugs used to verify
// the QA agent. Do not "fix" the bugs; tests depend on them.
//
// Planted bugs (Phase 1):
//  1. Crash: long-press the AppBar title -> platform channel -> the Android side
//     throws an uncaught exception on the main looper (FATAL EXCEPTION).
//  2. RenderFlex overflow: "Overflow demo" screen has a Row of fixed widths
//     (368 dp + 32 dp padding) that overflows only below 400 dp screen width.
//  3. Unhandled Dart exception: tap "Throw unhandled" -> an un-awaited async
//     function throws StateError('seeded unhandled exception'); the engine logs
//     "Unhandled Exception: Bad state: seeded unhandled exception" and the app
//     keeps running.
//
// Build for flutter-qa with:
//   flutter build apk --debug --dart-define=flutter.inspector.structuredErrors=false
// Debug builds default structuredErrors to true, which sends framework errors
// (overflow, EXCEPTION CAUGHT BY ...) to the VM service instead of logcat.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

const crashChannel = MethodChannel('dev.flutterqa.fixture/crash');

void main() {
  // Marker line: proves Dart print/debugPrint output reaches logcat.
  debugPrint('flutter-qa fixture: main() started');
  runApp(const FixtureApp());
}

class FixtureApp extends StatelessWidget {
  const FixtureApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Flutter QA Fixture',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(colorSchemeSeed: Colors.indigo, useMaterial3: true),
      home: const HomeScreen(),
    );
  }
}

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  Future<void> _crash() async {
    await crashChannel.invokeMethod<void>('crash');
  }

  // Planted bug 3: called without await, so nothing catches the error.
  Future<void> _seededUnhandled() async {
    await Future<void>.delayed(const Duration(milliseconds: 10));
    throw StateError('seeded unhandled exception');
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Semantics(
          container: true,
          identifier: 'appbar_title',
          child: GestureDetector(
            onLongPress: _crash,
            child: const Text('Flutter QA Fixture'),
          ),
        ),
      ),
      body: Semantics(
        identifier: 'home_list',
        child: ListView(
          children: [
            Semantics(
              container: true,
              identifier: 'open_overflow',
              child: ListTile(
                leading: const Icon(Icons.warning_amber_outlined),
                title: const Text('Overflow demo'),
                subtitle: const Text('Opens a row that overflows below 400 dp'),
                onTap: () => Navigator.of(context).push(
                  MaterialPageRoute<void>(builder: (_) => const OverflowScreen()),
                ),
              ),
            ),
            Semantics(
              container: true,
              identifier: 'throw_unhandled',
              child: ListTile(
                leading: const Icon(Icons.bug_report_outlined),
                title: const Text('Throw unhandled'),
                subtitle: const Text('Un-awaited async error (Unhandled Exception)'),
                onTap: () {
                  _seededUnhandled(); // not awaited on purpose
                },
              ),
            ),
            for (var i = 1; i <= 8; i++)
              Semantics(
                container: true,
                identifier: 'item_$i',
                child: ListTile(
                  leading: CircleAvatar(child: Text('$i')),
                  title: Text('Item $i'),
                  subtitle: Text('Fixture row $i'),
                  onTap: () {},
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class OverflowScreen extends StatelessWidget {
  const OverflowScreen({super.key});

  static const double boxWidth = 112; // 3 x 112 + 2 x 16 = 368 dp

  Widget _box(String label, Color color) => Container(
        width: boxWidth,
        height: 56,
        color: color,
        alignment: Alignment.center,
        child: Text(label, style: const TextStyle(color: Colors.white)),
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Overflow demo')),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('The row below needs 368 dp of width.'),
            const SizedBox(height: 16),
            Semantics(
              container: true,
              identifier: 'overflow_row',
              child: Row(
                children: [
                  _box('Fixed A', Colors.indigo),
                  const SizedBox(width: 16),
                  _box('Fixed B', Colors.teal),
                  const SizedBox(width: 16),
                  _box('Fixed C', Colors.deepOrange),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
