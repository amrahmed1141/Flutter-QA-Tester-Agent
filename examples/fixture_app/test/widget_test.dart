import 'package:fixture/main.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('home shows the list and the overflow entry', (tester) async {
    await tester.pumpWidget(const FixtureApp());
    expect(find.text('Flutter QA Fixture'), findsOneWidget);
    expect(find.text('Overflow demo'), findsOneWidget);
    expect(find.text('Item 1'), findsOneWidget);
  });
}
