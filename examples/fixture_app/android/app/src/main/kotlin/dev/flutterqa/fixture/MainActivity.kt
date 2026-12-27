package dev.flutterqa.fixture

import android.os.Handler
import android.os.Looper
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

// PLANTED BUG (flutter-qa fixture): the "crash" method throws an uncaught
// exception on the main looper. Exceptions thrown directly inside a
// MethodCallHandler are caught and logged by the Flutter embedding, so the
// throw is posted to the looper to produce a real FATAL EXCEPTION.
class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "dev.flutterqa.fixture/crash")
            .setMethodCallHandler { call, result ->
                if (call.method == "crash") {
                    result.success(null)
                    Handler(Looper.getMainLooper()).post {
                        throw IllegalStateException("flutter-qa fixture: planted crash from the platform channel")
                    }
                } else {
                    result.notImplemented()
                }
            }
    }
}
