# Bondly Android Build and Launch Readiness Report

**Date:** 2026-12-17

## Result

The malformed NDK installation was repaired and the Android debug APK builds
successfully. Flutter analysis and all 32 Flutter tests pass. No Android device
or emulator was connected, so installation and on-device launch remain
unverified.

## NDK diagnosis and repair

- Android SDK root: `C:\Users\Dell\AppData\Local\Android\sdk`
- The app uses `flutter.ndkVersion`, which resolves to NDK
  `27.0.12077973`.
- Before repair, `ndk\27.0.12077973` contained only `.installer\.installData`
  (171 bytes). It had no `source.properties`, NDK toolchain, or other package
  contents, so Gradle could not use it as an installed NDK.
- NDK `28.2.13676358` was intact, and SDK Manager listed
  `27.0.12077973` as an available package.
- The incomplete directory was preserved as
  `C:\Users\Dell\AppData\Local\Android\sdk\ndk\27.0.12077973.corrupt-backup-20261217`.
  SDK Manager installed NDK `27.0.12077973` at the expected path. Its
  `source.properties` now reports revision `27.0.12077973`.
- No project source or existing SDK installation was deleted.

## Toolchain and Android configuration

| Component | Version / value |
|---|---|
| Flutter | 3.41.6 stable |
| Dart | 3.11.4 |
| Java runtime | Oracle JDK 23.0.1 |
| Android Gradle Plugin | 8.9.1 |
| Gradle wrapper | 8.12 |
| Kotlin Android Gradle plugin | 2.1.0 |
| Android compile SDK | 36 |
| Android target SDK | 36 |
| Android minimum SDK | 24 |
| NDK | 27.0.12077973 |
| Application ID | `com.example.bondly` |

The app ID matches the package configured in
`android/app/google-services.json`. That file is present and points to a
development Firebase project; it does not prove that Firebase Auth, Firestore
rules, or backend Firebase credentials are configured and working. The
application ID is still the template-style `com.example.bondly`; choose the
final package name and register matching Firebase apps before release.

The generated APK manifest was inspected and contains `INTERNET`,
`RECORD_AUDIO`, and `CAMERA` permissions. The latter two are needed by the
Agora call flow, which also requests runtime permissions. The main manifest
previously nested permissions inside the activity; they were moved to the
manifest root so they are included in the built app.

Razorpay Flutter plugin `1.4.7` builds with this configuration. Its Android
dependency resolved to Razorpay Checkout SDK `1.6.41` in this build. This
confirms build compatibility only; no checkout or payment was performed.

## Changes made

- Reinstalled only the missing NDK version with Android SDK Manager, retaining
  the malformed directory as a backup.
- Corrected Android manifest placement and declared internet, microphone, and
  camera permissions at the manifest root.
- Changed Firebase startup handling so a Firebase initialization failure shows
  a clear configuration message instead of proceeding into auth-dependent
  navigation.
- Updated `BONDLY_MANUAL_SETUP_CHECKLIST.md` with the NDK result and remaining
  device setup items.

## Validation

| Command/check | Result |
|---|---|
| `flutter clean` | Passed |
| `flutter pub get` | Packages resolved, but command exited nonzero with a Windows symlink-support warning; enable Developer Mode and rerun for a clean exit |
| `flutter analyze` | Passed: no issues |
| `flutter test` | Passed: 32 tests |
| `flutter build apk --debug` | Passed; Gradle `assembleDebug` completed |
| APK manifest/package inspection | Passed: app ID and required permissions present |
| Android device detection | No Android device or emulator detected |

The APK build took about 965 seconds on this machine. The generated APK is
approximately 356 MiB, consistent with a debug build bundling the app's native
dependencies for multiple Android ABIs.

## APK and installation

APK:
`C:\Users\Dell\bondly\build\app\outputs\flutter-apk\app-debug.apk`

PowerShell installation and launch commands:

```powershell
$adb = "$env:LOCALAPPDATA\Android\sdk\platform-tools\adb.exe"
& $adb install -r "C:\Users\Dell\bondly\build\app\outputs\flutter-apk\app-debug.apk"
& $adb shell monkey -p com.example.bondly 1
```

The current API service default is the placeholder
`http://YOUR_EC2_ELASTIC_IP:8000`. Build a device-test APK with a reachable
development backend URL, for example:

```powershell
flutter build apk --debug --dart-define=BONDLY_API_URL=https://<reachable-dev-api>
```

For a physical device, the API must be reachable from that device. The
placeholder URL must not be used for testing. Use an HTTPS endpoint; plain HTTP
may be blocked by Android's cleartext policy.

## Remaining setup and blockers

- Windows Developer Mode is currently off; enable it in Windows **Settings >
  System > For developers**, then rerun `flutter pub get` to clear the
  symlink-support warning.
- Configure a reachable development API URL and confirm the backend is
  accessible from the target device.
- Configure Firebase Email/Password authentication, Firestore rules, and the
  backend Firebase service-account credentials for the selected project.
- Configure Agora credentials and notifications, then test microphone/camera
  permissions and real calls on two devices. Keep `CALL_BILLING_ENABLED=False`
  until real callback delivery and two-device calling have been verified.
- Configure Razorpay Test API keys and webhook settings on the backend, then
  complete a real sandbox checkout. No real payment was tested here.
- Android SDK Manager installed the SDK components required for this build.
  `flutter doctor -v` still reported some Android SDK licenses as unaccepted;
  review and accept any remaining licenses through `flutter doctor
  --android-licenses` if later SDK components require them.
- Install and launch the APK on a physical Android device; no device-level
  startup, network, Agora, or Razorpay behavior has yet been verified.

No deployment, database migration, commit, push, or paid-resource purchase was
performed.
