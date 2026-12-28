import 'package:flutter_test/flutter_test.dart';
import 'package:bondly/main.dart';

void main() {
  testWidgets('shows setup guidance when Firebase is unavailable', (
    tester,
  ) async {
    await tester.pumpWidget(const MyApp(
      firebaseReady: false,
      apiConfigured: true,
    ));

    expect(find.text('Firebase is not configured'), findsOneWidget);
    expect(
      find.text(
        'Check the Android Firebase configuration and project settings, '
        'then restart Bondly.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('shows API configuration error when API URL is missing', (
    tester,
  ) async {
    await tester.pumpWidget(const MyApp(
      firebaseReady: true,
      apiConfigured: false,
      apiError: 'API URL not configured.',
    ));

    expect(find.text('API Configuration Error'), findsOneWidget);
    expect(find.text('API URL not configured.'), findsOneWidget);
  });
}
