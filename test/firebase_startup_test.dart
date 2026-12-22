import 'package:flutter_test/flutter_test.dart';
import 'package:bondly/main.dart';

void main() {
  testWidgets('shows setup guidance when Firebase is unavailable', (
    tester,
  ) async {
    await tester.pumpWidget(const MyApp(firebaseReady: false));

    expect(find.text('Firebase is not configured'), findsOneWidget);
    expect(
      find.text(
        'Check the Android Firebase configuration and project settings, '
        'then restart Bondly.',
      ),
      findsOneWidget,
    );
  });
}
