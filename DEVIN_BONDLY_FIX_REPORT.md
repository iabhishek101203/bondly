# DEVIN_BONDLY_FIX_REPORT.md

**Report Date:** 2026-12-27
**Author:** Devin (Senior Full-Stack Engineer)
**Phase:** Phase 2 - Safe Fixes
**Status:** PROPOSED - AWAITING APPROVAL

---

## Executive Summary

This report documents proposed safe fixes for the Bondly application. All fixes are designed to:
1. Solve the immediate Android API connectivity issue
2. Add defensive validation to prevent similar issues
3. Preserve existing business rules and functionality
4. Maintain backward compatibility where possible
5. Not require external service configuration

**Important:** No code changes will be made until explicit user approval is received.

---

## Fix Categories

### Category 1: Critical - API Connectivity Fix (HIGH PRIORITY)

### Category 2: Defensive - API URL Validation (HIGH PRIORITY)

### Category 3: Security - Network Configuration (MEDIUM PRIORITY)

### Category 4: Infrastructure - Rate Limiting (MEDIUM PRIORITY)

---

## Category 1: Critical - API Connectivity Fix

### Issue 1.1: Build Command for Physical Device Testing

**Severity:** HIGH
**Impact:** Users cannot test on physical devices
**Risk:** LOW - Simple build command change

**Problem:**
The build command used `http://127.0.0.1:8000` which refers to the device itself on physical devices, not the host machine.

**Proposed Fix:**

Update build command to use host machine's actual IP address:

```bash
# Find host IP (Windows)
ipconfig

# Find host IP (Linux/Mac)
ifconfig

# Build with correct host IP (example)
flutter build apk --debug --dart-define=BONDLY_API_URL=http://192.168.1.100:8000
```

**Files Changed:** None (build command only)

**Testing:**
1. Verify device and host are on same network
2. Ping host IP from device
3. Build APK with correct IP
4. Install and test API connectivity

**Rollback:**
Use previous build command if needed (will not work on physical device)

---

### Issue 1.2: Remove Placeholder API URL Fallback

**Severity:** HIGH
**Impact:** Production builds could silently use invalid URL
**Risk:** LOW - Simple constant change with validation

**Problem:**
`lib/services/api_service.dart` has a placeholder fallback `http://YOUR_EC2_ELASTIC_IP:8000` that will never resolve.

**Proposed Fix:**

**File:** `lib/services/api_service.dart`

**Before (lines 20-23):**
```dart
const String _kBaseUrl = String.fromEnvironment(
  'BONDLY_API_URL',
  defaultValue: 'http://YOUR_EC2_ELASTIC_IP:8000',
);
```

**After:**
```dart
const String _kBaseUrl = String.fromEnvironment(
  'BONDLY_API_URL',
  defaultValue: '', // Remove placeholder - will fail fast if not set
);

/// Validates that API URL is configured and not a placeholder.
String get _validatedBaseUrl {
  if (_kBaseUrl.isEmpty) {
    throw StateError(
      'BONDLY_API_URL must be set at build time. '
      'Example: flutter run --dart-define=BONDLY_API_URL=http://10.0.2.2:8000'
    );
  }
  if (_kBaseUrl.contains('YOUR_EC2_ELASTIC_IP') || _kBaseUrl.contains('localhost')) {
    // Allow localhost in debug mode only
    if (!kDebugMode) {
      throw StateError(
        'BONDLY_API_URL must be a production HTTPS URL in release builds. '
        'Current value: $_kBaseUrl'
      );
    }
  }
  return _kBaseUrl;
}
```

**Update usage (line 91):**
```dart
// Before:
final uri = Uri.parse('$_kBaseUrl$path');

// After:
final uri = Uri.parse('$_validatedBaseUrl$path');
```

**Files Changed:**
- `lib/services/api_service.dart` (lines 20-23, 91, add getter)

**Testing:**
1. Build without `BONDLY_API_URL` - should throw clear error
2. Build with placeholder - should throw clear error in release mode
3. Build with localhost - should work in debug mode
4. Build with valid URL - should work normally

**Rollback:**
Revert to original placeholder fallback if issues arise.

---

## Category 2: Defensive - API URL Validation

### Issue 2.1: Add Startup Validation in main.dart

**Severity:** HIGH
**Impact:** Better error messages for configuration issues
**Risk:** LOW - Adds validation, no functional changes

**Problem:**
No validation at startup to detect missing or invalid API URL. Users see generic network errors instead of clear configuration errors.

**Proposed Fix:**

**File:** `lib/main.dart`

**Before (lines 6-18):**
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

  runApp(MyApp(firebaseReady: firebaseReady));
}
```

**After:**
```dart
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
```

**Update MyApp constructor (lines 21-24):**
```dart
// Before:
class MyApp extends StatelessWidget {
  const MyApp({super.key, required this.firebaseReady});

  final bool firebaseReady;

// After:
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
```

**Update build method (lines 28-39):**
```dart
// Before:
@override
Widget build(BuildContext context) {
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

// After:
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
```

**Add new error screen (after _FirebaseSetupErrorScreen):**
```dart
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
```

**Files Changed:**
- `lib/main.dart` (add validation, update MyApp, add error screen)

**Testing:**
1. Build without `BONDLY_API_URL` - should show API config error screen
2. Build with placeholder - should show API config error screen
3. Build with valid URL - should proceed normally
4. Firebase error should still show if Firebase fails

**Rollback:**
Revert to original main.dart if validation causes issues.

---

## Category 3: Security - Network Configuration

### Issue 3.1: Add Network Security Configuration

**Severity:** MEDIUM
**Impact:** Better security posture for production
**Risk:** LOW - Adds security, doesn't break existing HTTP for dev

**Problem:**
No network security configuration file exists. Android allows cleartext HTTP by default, which is not ideal for production.

**Proposed Fix:**

**New File:** `android/app/src/main/res/xml/network_security_config.xml`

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

**Update File:** `android/app/src/main/AndroidManifest.xml`

**Before (line 6):**
```xml
<application
    android:label="bondly"
    android:name="${applicationName}"
    android:icon="@mipmap/ic_launcher">
```

**After:**
```xml
<application
    android:label="bondly"
    android:name="${applicationName}"
    android:icon="@mipmap/ic_launcher"
    android:networkSecurityConfig="@xml/network_security_config">
```

**Files Changed:**
- `android/app/src/main/res/xml/network_security_config.xml` (NEW)
- `android/app/src/main/AndroidManifest.xml` (add attribute)

**Testing:**
1. Build APK - should succeed
2. Test with localhost - should work (cleartext allowed)
3. Test with HTTP production URL - should fail (cleartext blocked)
4. Test with HTTPS production URL - should work

**Rollback:**
Remove `android:networkSecurityConfig` attribute and delete XML file if issues arise.

---

## Category 4: Infrastructure - Rate Limiting

### Issue 4.1: Add DRF Rate Limiting

**Severity:** MEDIUM
**Impact:** Protects against API abuse
**Risk:** LOW - Adds throttling, won't affect normal usage

**Problem:**
No rate limiting configured in Django REST Framework. API endpoints are vulnerable to abuse.

**Proposed Fix:**

**File:** `bondly_backend/bondly_backend/settings.py`

**Before (lines 178-190):**
```python
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'apps.users.authentication.FirebaseAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
}
```

**After:**
```python
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'apps.users.authentication.FirebaseAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '20/hour',      # Unauthenticated requests (if any)
        'user': '1000/hour',    # Authenticated requests
        'gifts': '100/hour',    # Gift sending
        'payments': '20/hour',  # Payment operations
        'withdrawals': '10/hour', # Withdrawal requests
    },
}
```

**Add scope-specific throttling to views (example for gifts):**

**File:** `bondly_backend/apps/wallet/views.py`

**Before (gift endpoint):**
```python
class GiftView(generics.CreateAPIView):
    permission_classes = [IsAuthenticated]
    # ... existing code
```

**After:**
```python
from rest_framework.throttling import UserRateThrottle

class GiftRateThrottle(UserRateThrottle):
    scope = 'gifts'

class GiftView(generics.CreateAPIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [GiftRateThrottle]
    # ... existing code
```

**Files Changed:**
- `bondly_backend/bondly_backend/settings.py` (add throttling config)
- `bondly_backend/apps/wallet/views.py` (add throttle to gift endpoint)
- `bondly_backend/apps/payments/views.py` (add throttle to payment endpoints)
- `bondly_backend/apps/withdrawals/views.py` (add throttle to withdrawal endpoints)

**Testing:**
1. Run Django tests - should all pass
2. Test normal API usage - should work normally
3. Test rapid requests - should be throttled after limit
4. Check Django logs for throttle warnings

**Rollback:**
Remove throttling configuration if it causes issues.

---

## Summary of Proposed Changes

### Files to Modify:

1. **lib/services/api_service.dart**
   - Remove placeholder fallback
   - Add validation getter
   - Update URL usage

2. **lib/main.dart**
   - Add API URL validation at startup
   - Update MyApp constructor
   - Add API config error screen

3. **android/app/src/main/res/xml/network_security_config.xml** (NEW)
   - Add network security configuration

4. **android/app/src/main/AndroidManifest.xml**
   - Add networkSecurityConfig attribute

5. **bondly_backend/bondly_backend/settings.py**
   - Add DRF throttling configuration

6. **bondly_backend/apps/wallet/views.py**
   - Add throttle to gift endpoint

7. **bondly_backend/apps/payments/views.py**
   - Add throttle to payment endpoints

8. **bondly_backend/apps/withdrawals/views.py**
   - Add throttle to withdrawal endpoints

### Build Command Changes:

```bash
# Old (broken on physical device):
flutter build apk --debug --dart-define=BONDLY_API_URL=http://127.0.0.1:8000

# New (correct for physical device):
flutter build apk --debug --dart-define=BONDLY_API_URL=http://192.168.1.100:8000
```

---

## Testing Plan

### Pre-Deployment Testing:

1. **API URL Validation:**
   - [ ] Build without BONDLY_API_URL - shows error screen
   - [ ] Build with placeholder - shows error screen
   - [ ] Build with localhost - works in debug mode
   - [ ] Build with valid URL - works normally

2. **Network Security:**
   - [ ] HTTP to localhost - works (cleartext allowed)
   - [ ] HTTP to production domain - fails (cleartext blocked)
   - [ ] HTTPS to production domain - works

3. **Rate Limiting:**
   - [ ] Normal API usage - works
   - [ ] Rapid requests - throttled after limit
   - [ ] Django tests - all pass

4. **Integration:**
   - [ ] Firebase authentication - still works
   - [ ] Wallet balance - loads correctly
   - [ ] Daily rewards - loads correctly
   - [ ] Room discovery - works
   - [ ] Profile updates - works

### Physical Device Testing:

1. [ ] Connect device via ADB
2. [ ] Verify device and host on same network
3. [ ] Find host IP address
4. [ ] Build APK with correct host IP
5. [ ] Install APK
6. [ ] Complete Firebase registration/login
7. [ ] Verify wallet balance loads
8. [ ] Verify daily reward loads
9. [ ] Verify Django logs show requests

---

## Risk Assessment

### Low Risk Changes:

- ✅ API URL validation (defensive only)
- ✅ Network security config (adds security, preserves dev HTTP)
- ✅ Rate limiting (protects against abuse, generous limits)

### Medium Risk Changes:

- ⚠️ Removing placeholder fallback (could break existing builds)
  - **Mitigation:** Clear error messages guide users to fix build command

### No Risk Changes:

- ✅ Build command change (documentation only)

---

## Rollback Plan

If any fix causes issues:

1. **API URL Changes:** Revert `lib/services/api_service.dart` to original placeholder
2. **Startup Validation:** Revert `lib/main.dart` to original version
3. **Network Security:** Remove `android:networkSecurityConfig` attribute and delete XML file
4. **Rate Limiting:** Remove throttling configuration from settings.py and views

All changes are isolated and can be reverted independently.

---

## Business Rules Verification

All proposed fixes preserve existing business rules:

- ✅ Speaker receives 70% of eligible earnings (unchanged)
- ✅ Platform receives 30% (unchanged)
- ✅ V1 supports audio rooms only (unchanged)
- ✅ Withdrawals require manual admin approval (unchanged)
- ✅ Minimum withdrawal: 1,000 earning tokens (unchanged)
- ✅ One earning token = ₹0.50 (unchanged)
- ✅ Django wallet ledger is financial source of truth (unchanged)
- ✅ Firestore never independently authorizes financial credits (unchanged)
- ✅ Financial operations are server-authoritative, atomic and idempotent (unchanged)
- ✅ CALL_BILLING_ENABLED=False (unchanged)

---

## Dependencies

### External Dependencies:

None. All fixes use existing dependencies:
- Flutter/Dart (no new packages)
- Django REST Framework (throttling built-in)
- Android (network security config built-in)

### Internal Dependencies:

None. All fixes are independent and can be applied in any order.

---

## Next Steps

**Awaiting User Approval:**

1. Review proposed fixes
2. Approve or reject each fix category
3. Approve order of implementation
4. Approve testing plan

**After Approval:**

1. Implement approved fixes
2. Run automated tests
3. Build APK with correct API URL
4. Test on physical device
5. Document results in DEVIN_BONDLY_TEST_RESULTS.md

---

**Report Status:** PROPOSED - AWAITING APPROVAL
**Next Phase:** Phase 3 - Automated Verification (after approval)
