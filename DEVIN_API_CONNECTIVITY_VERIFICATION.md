# DEVIN_API_CONNECTIVITY_VERIFICATION.md

**Verification Date:** 2026-12-28
**Author:** Devin (Senior Full-Stack Engineer)
**Purpose:** Verify API connectivity diagnosis before implementing fixes

---

## Executive Summary

This report documents the verification of the API connectivity issue. The investigation confirms that the APK was built with `http://127.0.0.1:8000` as the API URL, but identifies an additional potential cause: **Android 10+ cleartext HTTP blocking**.

**Key Findings:**
1. ✅ APK was built with `--dart-define=BONDLY_API_URL=http://127.0.0.1:8000`
2. ✅ Django backend is running and responding on port 8000
3. ✅ ADB reverse forwarding should work with `127.0.0.1` when configured
4. ⚠️ **New Finding:** Android 10+ blocks cleartext HTTP by default - no network security config exists
5. ⚠️ No device was connected during verification to test ADB reverse forwarding

**Root Cause:** Likely a combination of:
1. Missing network security configuration allowing cleartext HTTP for localhost
2. Potential ADB reverse forwarding not active or device disconnected
3. Device and host may not be on same network if using LAN IP instead

---

## Verification Steps Performed

### 1. Django Backend Verification

**Command:**
```bash
cd bondly_backend
python manage.py runserver 0.0.0.0:8000
```

**Result:**
- Backend started successfully
- Listening on `0.0.0.0:8000` (all interfaces)

**HTTP Test:**
```bash
curl -v http://127.0.0.1:8000/api/users/me/
```

**Result:**
```
* Connected to 127.0.0.1 (127.0.0.1) port 8000
< HTTP/1.1 401 Unauthorized
{"detail":"Authentication credentials were not provided."}
```

**Conclusion:** ✅ Django backend is running and responding correctly on port 8000. The 401 response is expected for unauthenticated requests.

---

### 2. APK Build Verification

**Build Command Executed:**
```bash
flutter build apk --debug --dart-define=BONDLY_API_URL=http://127.0.0.1:8000 --target-platform android-arm64
```

**Result:**
```
√ Built build\app\outputs\flutter-apk\app-debug.apk
```

**APK Inspection:**
```bash
cd build/app/outputs/flutter-apk
unzip -l app-debug.apk | grep kernel_blob
```

**Result:**
```
63700000  1981-01-01 01:01   assets/flutter_assets/kernel_blob.bin
```

**Binary Content Search:**
```bash
unzip -p app-debug.apk assets/flutter_assets/kernel_blob.bin | grep -a "http://"
```

**Result (relevant lines):**
```
// For Flutter Web running locally, use http://localhost:8000
// For Android emulator, use http://10.0.2.2:8000
  defaultValue: 'http://YOUR_EC2_ELASTIC_IP:8000',
...
http://127.0.0.1:8000
```

**Conclusion:** ✅ The APK was successfully built with `http://127.0.0.1:8000` as the API URL. The placeholder comment is present in source code comments, but the actual compiled value is the correct `http://127.0.0.1:8000`.

---

### 3. ADB Device Verification

**Command:**
```bash
adb devices
```

**Result:**
```
List of devices attached
[empty]
```

**ADB Reverse Forwarding Check:**
```bash
adb reverse --list
```

**Result:**
```
error: no devices/emulators found
```

**Conclusion:** ⚠️ No Android device was connected during verification. Could not verify ADB reverse forwarding status.

---

### 4. Android Network Configuration Verification

**File:** `android/app/src/main/AndroidManifest.xml`

**Analysis:**
- ✅ INTERNET permission present (line 2)
- ❌ No `usesCleartextTraffic` attribute on `<application>` tag
- ❌ No `android:networkSecurityConfig` attribute on `<application>` tag

**Network Security Config:**
```bash
find android -name "network_security_config.xml"
```

**Result:**
```
No files found
```

**Conclusion:** ⚠️ **Critical Finding:** No network security configuration exists. Android 10 (API level 29) and above block cleartext HTTP by default. This could be blocking requests to `http://127.0.0.1:8000`.

---

## Root Cause Analysis

### Previous Diagnosis (From Phase 1)

**Claim:** `127.0.0.1` cannot work on physical Android devices.

**Correction:** This is **incorrect** when ADB reverse forwarding is active.

**How ADB Reverse Forwarding Works:**
```
adb reverse tcp:8000 tcp:8000
```

This command creates a reverse socket connection from the Android device to the host machine. When the app makes a request to `http://127.0.0.1:8000` on the device, it is forwarded to the host machine's port 8000.

### Actual Root Cause (Updated)

The root cause is likely one or more of the following:

**1. Android Cleartext HTTP Blocking (Most Likely)**
- Android 10+ blocks cleartext HTTP by default
- No network security config exists to allow cleartext for localhost
- The APK makes HTTP requests to `http://127.0.0.1:8000`
- Android blocks these requests at the network layer
- App sees connection failures before requests leave the device

**Evidence:**
- No `network_security_config.xml` file exists
- No `usesCleartextTraffic` attribute in AndroidManifest.xml
- OnePlus device likely runs Android 10 or above

**2. ADB Reverse Forwarding Not Active**
- Device may have been disconnected after ADB reverse was configured
- ADB reverse forwarding is not persistent across device reboots
- User may not have re-run `adb reverse tcp:8000 tcp:8000` after reconnecting

**Evidence:**
- No device connected during verification
- Could not verify ADB reverse status

**3. Device and Host Network Isolation (If Using LAN IP)**
- If using LAN IP (e.g., `192.168.1.100`) instead of `127.0.0.1`
- Device and host must be on same network
- Firewall may block connections

**Evidence:**
- User reported building with `http://127.0.0.1:8000`, not LAN IP
- This is less likely if ADB reverse forwarding was used

---

## Recommended Fix Strategy

### Priority 1: Add Network Security Configuration (Required for Android 10+)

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

### Priority 2: Add API URL Validation (Defensive)

Remove placeholder fallback and add validation in `lib/services/api_service.dart`:

```dart
const String _kBaseUrl = String.fromEnvironment(
  'BONDLY_API_URL',
  defaultValue: '', // Remove placeholder
);

String get _validatedBaseUrl {
  if (_kBaseUrl.isEmpty) {
    throw StateError(
      'BONDLY_API_URL must be set at build time. '
      'Example: flutter run --dart-define=BONDLY_API_URL=http://10.0.2.2:8000'
    );
  }
  return _kBaseUrl;
}
```

### Priority 3: Add Startup Validation (User-Friendly Error Messages)

Add validation in `lib/main.dart` to detect missing API URL at startup and show clear error screen.

### Priority 4: Document ADB Reverse Forwarding

Create clear documentation for physical device testing:

```bash
# Connect device
adb devices

# Configure reverse forwarding
adb reverse tcp:8000 tcp:8000

# Verify forwarding
adb reverse --list

# Build APK with localhost (works with ADB reverse)
flutter build apk --debug --dart-define=BONDLY_API_URL=http://127.0.0.1:8000

# OR build with LAN IP (works on same network without ADB reverse)
flutter build apk --debug --dart-define=BONDLY_API_URL=http://192.168.1.100:8000
```

---

## Testing Plan

### Before Implementing Fixes

1. Connect OnePlus device via ADB
2. Configure ADB reverse forwarding: `adb reverse tcp:8000 tcp:8000`
3. Verify forwarding: `adb reverse --list`
4. Install current APK (without network security config)
5. Launch app and observe network errors
6. Check Android logcat for network errors: `adb logcat | grep -i "network\|http\|cleartext"`

### After Implementing Fixes

1. Rebuild APK with network security config
2. Install new APK
3. Launch app and complete Firebase login
4. Verify wallet balance loads
5. Verify daily reward loads
6. Verify Django logs show requests
7. Test with LAN IP (optional, without ADB reverse)

---

## Conclusion

**Updated Root Cause:** The API connectivity issue is likely caused by **Android 10+ cleartext HTTP blocking**, not the use of `127.0.0.1` itself. ADB reverse forwarding should work correctly with `127.0.0.1` when active, but Android blocks cleartext HTTP requests by default on modern Android versions.

**Verification Status:** PARTIALLY COMPLETE
- ✅ Backend verified running
- ✅ APK build verified with correct URL
- ✅ Network configuration verified (missing cleartext allowance)
- ⚠️ ADB reverse forwarding not verified (no device connected)

**Next Steps:** Implement approved fixes starting with network security configuration, then add API URL validation and startup diagnostics.

---

**Verification Report Status:** COMPLETED
**Next Phase:** Phase 2 - Safe Fixes Implementation
