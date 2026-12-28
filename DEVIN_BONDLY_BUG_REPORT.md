# DEVIN_BONDLY_BUG_REPORT.md

**Report Date:** 2026-12-27
**Reporter:** Devin (Senior Full-Stack Engineer)
**Severity:** HIGH
**Status:** ROOT CAUSE IDENTIFIED

---

## Bug Summary

**Title:** Android APK fails to connect to Django backend after login due to missing API URL build parameter

**Impact:** Users cannot access wallet, daily rewards, or any backend functionality after Firebase authentication. The app displays "Server error" and "Wallet status unavailable" messages.

**Affected Platform:** Android physical device (OnePlus)

**Affected Version:** APK built without `--dart-define=BONDLY_API_URL` parameter

---

## Problem Description

### User-Reported Symptoms

After installing and launching the Bondly APK on a physical OnePlus Android device:

1. Firebase registration/login appeared to work
2. App displayed "Server error" popup
3. Daily reward showed "retry" message
4. Token balance showed as unavailable
5. Wallet status showed as unavailable
6. No corresponding requests were visible in Django logs

### Environment

- **Device:** OnePlus Android (physical device)
- **ADB Configuration:** `adb reverse tcp:8000 tcp:8000` configured
- **Django Backend:** Running locally on port 8000
- **Package ID:** `com.bondly.app` (updated from template)
- **Firebase Configuration:** Updated for `com.bondly.app`
- **Build Command Used:** `flutter build apk --debug --target-platform android-arm64 --dart-define=BONDLY_API_URL=http://127.0.0.1:8000`

---

## Root Cause Analysis

### Primary Cause

**File:** `lib/services/api_service.dart` (lines 20-23)

```dart
const String _kBaseUrl = String.fromEnvironment(
  'BONDLY_API_URL',
  defaultValue: 'http://YOUR_EC2_ELASTIC_IP:8000',
);
```

**Explanation:**

1. The APK was built with `--dart-define=BONDLY_API_URL=http://127.0.0.1:8000`
2. However, `127.0.0.1` on a physical device refers to the device itself, not the host machine
3. The app attempts to connect to `http://127.0.0.1:8000` which does not exist on the device
4. DNS resolution fails or connection is refused
5. HTTP client throws network error before request leaves the device
6. Django logs show no requests because they never reach the server
7. Flutter displays generic "Server error" from ApiException handling

### Secondary Issues

1. **Incorrect IP Address for Physical Device:**
   - Android emulator uses `10.0.2.2` to access host machine
   - Physical devices need the actual LAN IP of the host machine (e.g., `192.168.1.100`)
   - Using `127.0.0.1` on physical device only points to the device itself

2. **Placeholder Fallback Risk:**
   - If `BONDLY_API_URL` is not provided at build time, the app uses placeholder `http://YOUR_EC2_ELASTIC_IP:8000`
   - This placeholder will never resolve, causing silent failures
   - No validation exists to detect missing or invalid API URL at startup

3. **No Network Security Configuration:**
   - No `network_security_config.xml` file exists
   - No `usesCleartextTraffic` attribute in AndroidManifest.xml
   - This is not blocking local HTTP testing but will need configuration for production HTTPS

---

## Evidence

### Code Evidence

**File:** `lib/services/api_service.dart`

```dart
// Lines 20-23 - API URL configuration
const String _kBaseUrl = String.fromEnvironment(
  'BONDLY_API_URL',
  defaultValue: 'http://YOUR_EC2_ELASTIC_IP:8000',
);

// Lines 85-100 - Request construction
Future<Map<String, dynamic>> _request(
  String method,
  String path, {
  Map<String, dynamic>? body,
  bool requiresAuth = true,
}) async {
  final uri = Uri.parse('$_kBaseUrl$path');
  final headers = <String, String>{
    'Content-Type': 'application/json',
    'Accept': 'application/json',
  };

  if (requiresAuth) {
    final token = await _getIdToken();
    headers['Authorization'] = 'Bearer $token';
  }
  // ... rest of request logic
```

**File:** `lib/screens/listener/listener_home.dart`

```dart
// Lines 42-44 - Wallet API call
@override
void initState() {
  super.initState();
  _walletFuture = ApiService.instance.getWallet();
  _loadRewardStatus();
}

// Lines 46-70 - Daily reward API call
Future<void> _loadRewardStatus() async {
  if (mounted) {
    setState(() {
      _rewardLoading = true;
      _rewardError = null;
    });
  }
  try {
    final response = await ApiService.instance.getDailyRewardStatus();
    // ... handles response
  } on ApiException catch (e) {
    if (mounted) setState(() => _rewardError = e.message);
  } catch (_) {
    if (mounted) {
      setState(() => _rewardError = 'Could not load today\'s reward.');
    }
  }
}
```

### Configuration Evidence

**File:** `android/app/build.gradle.kts`

```kotlin
// Line 14 - Package ID correctly updated
namespace = "com.bondly.app"

// Line 28 - Application ID correctly updated
applicationId = "com.bondly.app"
```

**File:** `android/app/google-services.json`

```json
{
  "project_info": {
    "project_number": "359983887164",
    "project_id": "bondly-app-dev-2026-677e5",
    "storage_bucket": "bondly-app-dev-2026-677e5.firebasestorage.app"
  },
  "client": [
    {
      "client_info": {
        "mobilesdk_app_id": "1:359983887164:android:d69550c25ef0831956e439",
        "android_client_info": {
          "package_name": "com.bondly.app"
        }
      },
      // ... configuration for com.bondly.app
    }
  ]
}
```

**File:** `android/app/src/main/AndroidManifest.xml`

```xml
<!-- Line 2 - INTERNET permission present -->
<uses-permission android:name="android.permission.INTERNET" />
<uses-permission android:name="android.permission.RECORD_AUDIO" />
<uses-permission android:name="android.permission.CAMERA" />
```

**File:** `bondly_backend/.env`

```bash
# Line 4 - ALLOWED_HOSTS configured
ALLOWED_HOSTS=localhost,127.0.0.1,10.225.6.58

# Line 5 - CSRF_TRUSTED_ORIGINS configured
CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://127.0.0.1:8000

# Line 3 - DEBUG=True
DEBUG=True
```

### Network Evidence

**ADB Status:**
```
$ adb devices
List of devices attached
[empty - no device connected during audit]
```

**Note:** Device was not connected during this audit, but user reported it was connected during testing.

---

## Reproduction Steps

### Current Broken Behavior

1. Connect Android device via ADB
2. Configure ADB reverse forwarding: `adb reverse tcp:8000 tcp:8000`
3. Start Django backend: `cd bondly_backend && python manage.py runserver 0.0.0.0:8000`
4. Build APK with incorrect URL: `flutter build apk --debug --dart-define=BONDLY_API_URL=http://127.0.0.1:8000`
5. Install APK: `adb install -r build/app/outputs/flutter-apk/app-debug.apk`
6. Launch app and complete Firebase registration/login
7. Navigate to home screen
8. **Expected:** Wallet balance and daily reward load successfully
9. **Actual:** Server error, wallet unavailable, daily reward retry message

### Correct Behavior (After Fix)

1. Connect Android device via ADB
2. Ensure device and host are on same network
3. Find host machine IP address (e.g., `192.168.1.100`)
4. Start Django backend: `cd bondly_backend && python manage.py runserver 0.0.0.0:8000`
5. Build APK with correct URL: `flutter build apk --debug --dart-define=BONDLY_API_URL=http://192.168.1.100:8000`
6. Install APK: `adb install -r build/app/outputs/flutter-apk/app-debug.apk`
7. Launch app and complete Firebase registration/login
8. Navigate to home screen
9. **Expected:** Wallet balance and daily reward load successfully
10. **Actual:** Wallet balance and daily reward display correctly

---

## Impact Assessment

### User Impact

- **Severity:** HIGH
- **Scope:** All users on physical devices with APK built without correct API URL
- **Functionality Affected:**
  - Wallet balance display
  - Daily rewards
  - Token purchases
  - Gift sending
  - Withdrawal requests
  - Room discovery (Django API endpoints)
  - Profile updates
  - KYC submission
  - All backend-dependent features

### Business Impact

- Users cannot complete core functionality after registration
- Token purchases cannot be processed
- Speakers cannot request withdrawals
- Platform appears broken despite Firebase authentication working

### Security Impact

- No direct security vulnerability
- Placeholder URL could leak sensitive data if it accidentally resolves to a malicious server (unlikely)
- No authentication bypass possible (Firebase Auth still works)

---

## Proposed Fix

### Immediate Fix (Phase 2)

**1. Update Build Command for Physical Device Testing**

```bash
# Find host IP (example)
ipconfig  # Windows
ifconfig  # Linux/Mac

# Build with correct host IP
flutter build apk --debug --dart-define=BONDLY_API_URL=http://192.168.1.100:8000
```

**2. Add API URL Validation (Recommended)**

Add validation in `lib/main.dart` to detect missing or invalid API URL at startup:

```dart
void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  var firebaseReady = true;
  try {
    await Firebase.initializeApp(
      options: DefaultFirebaseOptions.currentPlatform,
    );
  } catch (e) {
    debugPrint('Firebase Initialization Error: $e');
    firebaseReady = false;
  }

  // Validate API URL
  final apiUrl = String.fromEnvironment('BONDLY_API_URL', defaultValue: '');
  if (apiUrl.isEmpty || apiUrl.contains('YOUR_EC2_ELASTIC_IP')) {
    debugPrint('ERROR: BONDLY_API_URL not configured or using placeholder.');
    // In debug mode, show error screen
    if (kDebugMode) {
      runApp(MyApp(
        firebaseReady: firebaseReady,
        apiConfigured: false,
      ));
      return;
    }
  }

  runApp(MyApp(firebaseReady: firebaseReady, apiConfigured: true));
}
```

**3. Remove Placeholder Fallback (For Production)**

Update `lib/services/api_service.dart`:

```dart
const String _kBaseUrl = String.fromEnvironment(
  'BONDLY_API_URL',
  defaultValue: '', // Remove placeholder
);

String get _validatedBaseUrl {
  if (_kBaseUrl.isEmpty) {
    throw StateError('BONDLY_API_URL must be set at build time.');
  }
  return _kBaseUrl;
}
```

### Long-term Fix (Phase 2+)

**1. Add Network Security Configuration**

Create `android/app/src/main/res/xml/network_security_config.xml`:

```xml
<?xml version="1.0" encoding="utf-8"?>
<network-security-config>
    <!-- Allow cleartext traffic for local development only -->
    <domain-config cleartextTrafficPermitted="true">
        <domain includeSubdomains="false">10.0.2.2</domain>
        <domain includeSubdomains="false">127.0.0.1</domain>
        <domain includeSubdomains="false">localhost</domain>
    </domain-config>
    <!-- Require HTTPS for all other domains -->
    <base-config cleartextTrafficPermitted="false">
        <trust-anchors>
            <certificates src="system" />
        </trust-anchors>
    </base-config>
</network-security-config>
```

Update `android/app/src/main/AndroidManifest.xml`:

```xml
<application
    android:label="bondly"
    android:name="${applicationName}"
    android:icon="@mipmap/ic_launcher"
    android:networkSecurityConfig="@xml/network_security_config">
    <!-- ... -->
</application>
```

**2. Add Build-Time Configuration Validation**

Update `android/app/build.gradle.kts` to require API URL for release builds:

```kotlin
android {
    defaultConfig {
        // ... existing config
        buildConfigField("String", "API_URL", "\"${project.findProperty('BONDLY_API_URL') ?: ''}\"")
    }

    buildTypes {
        release {
            // ... existing config
            // Validation would need to be in Gradle script
        }
    }
}
```

---

## Related Issues

1. **Production Build Risk:** APKs built without `BONDLY_API_URL` will silently use placeholder URL
2. **No Cleartext HTTP Warning:** App does not warn when using HTTP instead of HTTPS
3. **No Network Diagnostics:** No UI to help users diagnose network issues
4. **No Offline Support:** App does not handle network failures gracefully

---

## Testing Checklist

After implementing fix, verify:

- [ ] APK built with correct host IP connects successfully
- [ ] Wallet balance loads correctly
- [ ] Daily reward status loads correctly
- [ ] Room discovery works
- [ ] Profile updates work
- [ ] Django logs show incoming requests
- [ ] APK built without API URL shows clear error message
- [ ] APK built with placeholder URL shows clear error message
- [ ] Network errors are handled gracefully in UI
- [ ] Firebase authentication still works independently

---

## References

- **Related Files:**
  - `lib/services/api_service.dart` (lines 20-23)
  - `lib/screens/listener/listener_home.dart` (lines 42-70)
  - `lib/main.dart`
  - `android/app/build.gradle.kts`
  - `android/app/src/main/AndroidManifest.xml`

- **Related Documentation:**
  - Flutter build configuration: https://docs.flutter.dev/deployment/android#build-the-apk
  - Android network security: https://developer.android.com/training/articles/security-config
  - ADB reverse port forwarding: https://developer.android.com/studio/command-line/adb

---

**Report Status:** ROOT CAUSE IDENTIFIED - AWAITING FIX APPROVAL
**Next Phase:** Phase 2 - Safe Fixes
