import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/material.dart';
import 'screens/landing_screen.dart';
import 'firebase_options.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();

  // Validate API URL early
  final apiUrl = String.fromEnvironment('BONDLY_API_URL', defaultValue: '');
  bool apiConfigured = true;
  String? apiError;

  if (apiUrl.isEmpty) {
    apiConfigured = false;
    apiError = 'API URL not configured. '
        'Build with: --dart-define=BONDLY_API_URL=http://your-api:8000';
  } else if (apiUrl.contains('YOUR_EC2_ELASTIC_IP')) {
    apiConfigured = false;
    apiError = 'API URL is using placeholder. '
        'Build with: --dart-define=BONDLY_API_URL=http://your-api:8000';
  }

  // Firebase initialization
  var firebaseReady = true;
  try {
    await Firebase.initializeApp(
      options: DefaultFirebaseOptions.currentPlatform,
    );
  } catch (e) {
    debugPrint('Firebase Initialization Error: $e');
    firebaseReady = false;
  }

  runApp(MyApp(
    firebaseReady: firebaseReady,
    apiConfigured: apiConfigured,
    apiError: apiError,
  ));
}

class MyApp extends StatelessWidget {
  const MyApp({
    super.key,
    required this.firebaseReady,
    required this.apiConfigured,
    this.apiError,
  });

  final bool firebaseReady;
  final bool apiConfigured;
  final String? apiError;

  @override
  Widget build(BuildContext context) {
    // Show API config error first if applicable
    if (!apiConfigured) {
      return MaterialApp(
        title: 'Bondly',
        debugShowCheckedModeBanner: false,
        theme: ThemeData(
          fontFamily: 'Roboto',
          colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFFE94057)),
          useMaterial3: true,
        ),
        home: _ApiConfigErrorScreen(apiError: apiError ?? 'Unknown API configuration error'),
      );
    }

    return MaterialApp(
      title: 'Bondly',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        fontFamily: 'Roboto',
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFFE94057)),
        useMaterial3: true,
      ),
      home: firebaseReady
          ? const LandingScreen()
          : const _FirebaseSetupErrorScreen(),
    );
  }
}

class _FirebaseSetupErrorScreen extends StatelessWidget {
  const _FirebaseSetupErrorScreen();

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: Center(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.cloud_off_outlined, size: 48),
              SizedBox(height: 16),
              Text(
                'Firebase is not configured',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
                textAlign: TextAlign.center,
              ),
              SizedBox(height: 8),
              Text(
                'Check the Android Firebase configuration and project settings, '
                'then restart Bondly.',
                textAlign: TextAlign.center,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ApiConfigErrorScreen extends StatelessWidget {
  const _ApiConfigErrorScreen({required this.apiError});

  final String apiError;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.cloud_off_outlined, size: 48),
              const SizedBox(height: 16),
              const Text(
                'API Configuration Error',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 8),
              Text(
                apiError,
                style: const TextStyle(fontSize: 14),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 16),
              const Text(
                'Please rebuild the app with the correct API URL.',
                style: TextStyle(fontSize: 12, color: Colors.grey),
                textAlign: TextAlign.center,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
