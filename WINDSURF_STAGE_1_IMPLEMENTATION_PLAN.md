# Stage 1 Implementation Plan - Android Application ID and Release Signing

**Status:** FINALIZED - Awaiting Implementation Authorization
**Last Updated:** 2026-12-23
**Objective:** Transition from `com.example.bondly` to `com.bondly.app` with secure release signing

---

## Executive Summary

This plan implements the approved Stage 1 decisions:
- **New Application ID:** `com.bondly.app`
- **Keystore Management:** Passwords in personal password manager, two encrypted backups
- **Build Configuration:** Separate debug and release signing, release builds never fall back to debug

**Files to Modify:** 5 files
**Files to Create:** 3 files (2 will be git-ignored)
**Manual Actions Required:** 4 (keystore generation, Firebase registration, backups)

---

## Task 1: Android Application ID Migration

### 1.1 Required File Changes

#### File 1: `android/app/build.gradle.kts`

**Lines to Change:**
- Line 12: `namespace = "com.example.bondly"` → `namespace = "com.bondly.app"`
- Line 27: `applicationId = "com.example.bondly"` → `applicationId = "com.bondly.app"`

**Proposed Change:**
```kotlin
android {
    namespace = "com.bondly.app"  // CHANGED from com.example.bondly
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_11.toString()
    }

    defaultConfig {
        applicationId = "com.bondly.app"  // CHANGED from com.example.bondly
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    // ... rest of file
}
```

**Both namespace and applicationId must change:**
- `namespace` determines the Kotlin/Java package structure for R class generation
- `applicationId` determines the final APK package ID (what Android sees)
- They should match for consistency

---

#### File 2: `android/app/src/main/kotlin/com/example/bondly/MainActivity.kt`

**Action Required:** Move file to new path and update package declaration

**Current Path:** `android/app/src/main/kotlin/com/example/bondly/MainActivity.kt`
**New Path:** `android/app/src/main/kotlin/com/bondly/app/MainActivity.kt`

**Proposed Change:**
```kotlin
package com.bondly.app  // CHANGED from com.example.bondly

import io.flutter.embedding.android.FlutterActivity

class MainActivity : FlutterActivity()
```

**Directory Structure Change:**
```
Before:
android/app/src/main/kotlin/com/example/bondly/MainActivity.kt

After:
android/app/src/main/kotlin/com/bondly/app/MainActivity.kt
```

---

#### File 3: `lib/firebase_options.dart`

**Lines to Change:**
- Line 67: `iosBundleId: 'com.example.bondly'` → `iosBundleId: 'com.bondly.app'`
- Line 76: `iosBundleId: 'com.example.bondly'` → `iosBundleId: 'com.bondly.app'`

**Proposed Change:**
```dart
  static const FirebaseOptions ios = FirebaseOptions(
    apiKey: 'AIzaSyAiJpU0uh5s-xBLLCtfy4Xz_ypd7ZVfMAk',
    appId: '1:359983887164:ios:a599518fe0d6a5f156e439',
    messagingSenderId: '359983887164',
    projectId: 'bondly-app-dev-2026-677e5',
    storageBucket: 'bondly-app-dev-2026-677e5.firebasestorage.app',
    iosBundleId: 'com.bondly.app',  // CHANGED from com.example.bondly
  );

  static const FirebaseOptions macos = FirebaseOptions(
    apiKey: 'AIzaSyAiJpU0uh5s-xBLLCtfy4Xz_ypd7ZVfMAk',
    appId: '1:359983887164:ios:a599518fe0d6a5f156e439',
    messagingSenderId: '359983887164',
    projectId: 'bondly-app-dev-2026-677e5',
    storageBucket: 'bondly-app-dev-2026-677e5.firebasestorage.app',
    iosBundleId: 'com.bondly.app',  // CHANGED from com.example.bondly
  );
```

**Note:** Android Firebase options (lines 53-59) do not explicitly include package ID - they use `appId` which is Firebase-specific. The package ID is configured in Firebase Console, not in this file.

---

### 1.2 Firebase Console Actions (Manual)

**IMPORTANT:** Do NOT delete the existing `com.example.bondly` registration until new configuration is verified.

**Step 1: Add New Android App to Firebase Project**
1. Go to Firebase Console: https://console.firebase.google.com/
2. Select project: `bondly-app-dev-2026-677e5`
3. Click "Add app" → Android icon
4. Enter package ID: `com.bondly.app`
5. (Optional) Enter app nickname: "Bondly Android (Production)"
6. (Optional) Enter debug signing certificate SHA-1 (can skip for now)
7. Click "Register app"

**Step 2: Download google-services.json**
1. After registration, Firebase will provide `google-services.json`
2. Download the file
3. Place it at: `android/app/google-services.json`
4. **Do NOT commit this file** (already in .gitignore)

**Step 3: Verify New App Registration**
1. In Firebase Console, navigate to Project Settings
2. Scroll to "Your apps" section
3. Verify both `com.example.bondly` and `com.bondly.app` are listed
4. Keep both registrations until migration is complete

**Step 4: Regenerate Firebase Options (After google-services.json is placed)**
```bash
# From project root
flutterfire configure
```
This will update `lib/firebase_options.dart` with the new Android configuration.

**Step 5: Remove Old Registration (After Verification)**
Once the new configuration is verified working:
1. In Firebase Console → Project Settings → Your apps
2. Find `com.example.bondly`
3. Click the three-dot menu → "Remove app"
4. Confirm removal

---

### 1.3 Additional Inspection Results

**Files with NO package ID references:**
- `android/app/src/main/AndroidManifest.xml` - No package ID reference (uses `${applicationName}`)
- `android/build.gradle.kts` - No package ID reference
- `android/settings.gradle.kts` - No package ID reference
- `android/local.properties` - No package ID reference

**Hardcoded Package References Found:**
1. `android/app/build.gradle.kts` - namespace and applicationId ✓
2. `android/app/src/main/kotlin/com/example/bondly/MainActivity.kt` - package declaration ✓
3. `lib/firebase_options.dart` - iOS bundle IDs ✓

**No other locations require changes.**

---

## Task 2: Release Keystore Configuration

### 2.1 Keystore Generation (Manual)

**Prerequisites:**
- Java JDK installed (keytool is part of JDK)
- Password manager ready to store passwords
- Two encrypted backup locations ready

**Command to Execute:**
```bash
# Navigate to android directory
cd android

# Generate keystore
keytool -genkey -v -keystore app/release.keystore -alias bondly -keyalg RSA -keysize 2048 -validity 10000
```

**Prompts You Will See:**
```
Enter keystore password: [enter password from password manager]
Re-enter new password: [confirm password]
What is your first and last name?
  [Unknown]:  [your name or organization]
What is the name of your organizational unit?
  [Unknown]:  [leave blank or enter unit]
What is the name of your organization?
  [Unknown]:  [your organization name]
What is the name of your City or Locality?
  [Unknown]:  [your city]
What is the name of your State or Province?
  [Unknown]:  [your state/province]
What is the two-letter country code for this unit?
  [Unknown]:  [your country code, e.g., IN, US]
Is CN=Your Name, OU=Unknown, O=Your Org, L=Your City, ST=Your State, C=XX correct?
  [no]:  yes

Enter key password for <bondly>
        (RETURN if same as keystore password): [press ENTER to use same password]
```

**Passwords to Store in Password Manager:**
1. Keystore password (min 6 characters)
2. Key password (if different from keystore password)

**Recommendation:** Use the same password for both to simplify management.

---

### 2.2 File Changes for Release Signing

#### File 4: `android/app/build.gradle.kts` - Add Signing Configuration

**Location:** Insert before the `buildTypes` block (after line 34)

**Proposed Addition:**
```kotlin
    // ... defaultConfig block ...

    // ── Signing Configurations ───────────────────────────────────────────
    signingConfigs {
        // Debug signing: use default debug keystore (no changes needed)
        debug {
            // Uses Android's default debug keystore automatically
        }

        // Release signing: load from key.properties
        create("release") {
            // Load properties from key.properties file
            val keystorePropertiesFile = rootProject.file("key.properties")
            val keystoreProperties = Properties()
            if (keystorePropertiesFile.exists()) {
                keystoreProperties.load(keystorePropertiesFile.inputStream())
            } else {
                throw GradleException(
                    "key.properties not found. Release build requires release signing credentials. " +
                    "Create android/key.properties with RELEASE_STORE_FILE, RELEASE_STORE_PASSWORD, " +
                    "RELEASE_KEY_ALIAS, and RELEASE_KEY_PASSWORD."
                )
            }

            storeFile = file(keystoreProperties["RELEASE_STORE_FILE"] as String)
            storePassword = keystoreProperties["RELEASE_STORE_PASSWORD"] as String
            keyAlias = keystoreProperties["RELEASE_KEY_ALIAS"] as String
            keyPassword = keystoreProperties["RELEASE_KEY_PASSWORD"] as String
        }
    }

    buildTypes {
        debug {
            // Explicitly use debug signing (default behavior)
            signingConfig = signingConfigs.getByName("debug")
        }

        release {
            // Use release signing configuration
            signingConfig = signingConfigs.getByName("release")
            // IMPORTANT: No fallback to debug signing
        }
    }
```

**Full Modified File Structure:**
```kotlin
plugins {
    id("com.android.application")
    id("com.google.gms.google-services")
    id("kotlin-android")
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.bondly.app"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_11.toString()
    }

    defaultConfig {
        applicationId = "com.bondly.app"
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    // ── Signing Configurations ───────────────────────────────────────────
    signingConfigs {
        debug {
            // Uses Android's default debug keystore automatically
        }

        create("release") {
            val keystorePropertiesFile = rootProject.file("key.properties")
            val keystoreProperties = Properties()
            if (keystorePropertiesFile.exists()) {
                keystoreProperties.load(keystorePropertiesFile.inputStream())
            } else {
                throw GradleException(
                    "key.properties not found. Release build requires release signing credentials. " +
                    "Create android/key.properties with RELEASE_STORE_FILE, RELEASE_STORE_PASSWORD, " +
                    "RELEASE_KEY_ALIAS, and RELEASE_KEY_PASSWORD."
                )
            }

            storeFile = file(keystoreProperties["RELEASE_STORE_FILE"] as String)
            storePassword = keystoreProperties["RELEASE_STORE_PASSWORD"] as String
            keyAlias = keystoreProperties["RELEASE_KEY_ALIAS"] as String
            keyPassword = keystoreProperties["RELEASE_KEY_PASSWORD"] as String
        }
    }

    buildTypes {
        debug {
            signingConfig = signingConfigs.getByName("debug")
        }

        release {
            signingConfig = signingConfigs.getByName("release")
        }
    }
}

flutter {
    source = "../.."
}
```

**Key Features:**
- Debug builds use default debug keystore (no changes needed)
- Release builds require `key.properties` file
- If `key.properties` missing, Gradle fails with clear error message
- No fallback to debug signing for release builds
- Explicit debug signing configuration for clarity

---

#### File 5: `android/key.properties` - NEW FILE (Git-Ignored)

**Location:** `android/key.properties`

**Content (DO NOT COMMIT):**
```properties
RELEASE_STORE_FILE=app/release.keystore
RELEASE_STORE_PASSWORD=your_keystore_password
RELEASE_KEY_ALIAS=bondly
RELEASE_KEY_PASSWORD=your_key_password
```

**Password Instructions:**
1. Retrieve keystore password from password manager
2. Retrieve key password from password manager (if different)
3. Replace `your_keystore_password` with actual keystore password
4. Replace `your_key_password` with actual key password
5. Save file
6. **Verify file is in .gitignore** (see Task 3)

**Path Note:** `RELEASE_STORE_FILE` is relative to `android/` directory, so `app/release.keystore` points to `android/app/release.keystore`.

---

#### File 6: `android/app/release.keystore` - NEW FILE (Git-Ignored)

**Location:** `android/app/release.keystore`

**Created by:** keytool command in Task 2.1

**Do NOT:**
- Commit this file to git
- Share this file
- Upload this file to cloud storage without encryption
- Lose this file (cannot recover without backups)

---

### 2.3 Gradle Loading Behavior

**How Gradle Loads key.properties:**
- The `Properties().load()` method reads the file at build time
- The file is read from `rootProject.file("key.properties")` which is `android/key.properties`
- If file doesn't exist, Gradle throws the configured error message
- The file is NOT automatically loaded - we explicitly load it in the signing configuration

**Verification:** The proposed code explicitly checks for file existence and throws a clear error if missing. Release builds will fail without the file.

---

## Task 3: Git Security Verification

### 3.1 Current .gitignore Status

**Root `.gitignore` (Lines 23-34):**
```
# ── Secrets / Credentials (NEVER commit these) ──────────────────────
.env
.env.*
!.env.example
*.pem
*.key
firebase-credentials.json
google-services.json
GoogleService-Info.plist
service-account*.json
*secret*
*credentials*.json
```

**Android `.gitignore` (Lines 10-13):**
```
# Remember to never publicly share your keystore.
# See https://flutter.dev/to/reference-keystore
key.properties
**/*.keystore
**/*.jks
```

### 3.2 Verification Results

**Files to be Protected:**
- `android/key.properties` - Covered by `key.properties` in android/.gitignore ✓
- `android/app/release.keystore` - Covered by `**/*.keystore` in android/.gitignore ✓
- `android/app/google-services.json` - Covered by `google-services.json` in root .gitignore ✓

**Status:** All required files are already protected by .gitignore. **No changes needed.**

### 3.3 Additional Verification Command

**Before committing changes, run:**
```bash
# Check if any keystore or key files would be committed
git status
git add --dry-run android/

# Verify key.properties and release.keystore are not staged
git check-ignore -v android/key.properties
git check-ignore -v android/app/release.keystore
```

Both commands should indicate the files are ignored.

---

## Task 4: Backup and Recovery Procedure

### 4.1 Creating Encrypted Keystore Backups

**Backup Location 1: Encrypted USB Drive**
```bash
# Copy keystore to USB drive
cp android/app/release.keystore /path/to/usb/bondly-release-keystore.jks

# Encrypt the copy (using 7-Zip or similar on Windows)
# - Use AES-256 encryption
# - Use a strong password (different from keystore password)
# - Store the encryption password in password manager
```

**Backup Location 2: Encrypted Cloud Storage**
```bash
# Copy keystore to temporary location
cp android/app/release.keystore /tmp/bondly-release-keystore.jks

# Encrypt with 7-Zip or similar
# Upload encrypted archive to cloud storage (Google Drive, Dropbox, etc.)
# Store encryption password in password manager
```

**Password Storage:**
- Keystore password: Primary password manager (e.g., Bitwarden, 1Password)
- Key password: Same entry as keystore password (if using same password)
- Backup encryption passwords: Separate entries in password manager with labels:
  - "Bondly Keystore Backup 1 - USB Encryption"
  - "Bondly Keystore Backup 2 - Cloud Encryption"

### 4.2 Verifying Backups

**Verification Command:**
```bash
# From each backup location, test the keystore
keytool -list -v -keystore /path/to/backup/bondly-release-keystore.jks -alias bondly

# Expected output:
# Alias name: bondly
# Creation date: [date]
# Entry type: PrivateKeyEntry
# Certificate chain length: 1
# Certificate[1]:
# Owner: CN=Your Name, ...
# ...
```

**What to Verify:**
- Keystore opens with correct password
- Alias "bondly" exists
- Certificate details match what you entered during generation
- No errors during listing

### 4.3 Recovery Procedure (If Development Computer Lost)

**Scenario:** Development computer is lost, stolen, or destroyed.

**Recovery Steps:**

1. **Restore from Backup:**
   ```bash
   # Copy encrypted backup from USB or cloud
   # Decrypt using backup encryption password
   # Place restored file at: android/app/release.keystore
   ```

2. **Restore key.properties:**
   - Create new `android/key.properties`
   - Retrieve keystore and key passwords from password manager
   - Fill in the file with restored paths and passwords

3. **Verify Recovery:**
   ```bash
   cd android
   ./gradlew assembleRelease
   ```
   Build should succeed if keystore and passwords are correct.

4. **Regenerate google-services.json:**
   - Go to Firebase Console
   - Download `google-services.json` for `com.bondly.app`
   - Place at `android/app/google-services.json`

5. **Test Build:**
   ```bash
   flutter build apk --release
   ```
   APK should build and sign correctly.

### 4.4 Google Play App Signing Explained

**What is Google Play App Signing?**
- Google Play manages your app signing key
- You upload an "upload key" to sign APKs
- Google Play re-signs with their "app signing key"
- Benefits: Google protects your signing key, you can rotate upload keys if compromised

**Implications for Bondly:**

**Option A: Use Google Play App Signing (Recommended)**
1. Generate release keystore as planned (this becomes your "upload key")
2. When uploading first release to Play Console:
   - Enable "Google Play App Signing"
   - Upload your APK signed with your keystore
   - Google generates their own "app signing key"
3. Your keystore becomes the "upload key" (used for future uploads)
4. Google's key becomes the "app signing key" (used for final APK signing)
5. If your keystore is lost, you can request upload key rotation from Google

**Option B: Manage Your Own Signing Key**
1. Generate release keystore as planned
2. When uploading to Play Console:
   - Decline "Google Play App Signing"
   - Your keystore remains the only signing key
3. If your keystore is lost, you cannot update the app
4. You must republish as a new app with new package ID

**Recommendation:** Use Option A (Google Play App Signing) for:
- Key protection (Google stores app signing key)
- Recovery capability (can rotate upload key if needed)
- Industry standard practice

**What You Need to Do Now:**
- Generate keystore as planned (this will be your upload key)
- No additional action until first Play Console upload
- Decision point will be presented during Play Console setup

---

## Task 5: Firebase Migration Detailed Steps

### 5.1 Pre-Migration Checklist

- [ ] New package ID decided: `com.bondly.app` ✓
- [ ] Password manager ready for keystore passwords
- [ ] Two backup locations ready
- [ ] Firebase Console access available
- [ ] FlutterFire CLI installed (or will install)

### 5.2 Step-by-Step Firebase Migration

**Step 1: Register New Android App**
1. Open: https://console.firebase.google.com/
2. Select project: `bondly-app-dev-2026-677e5`
3. Click: "Add app" → Android icon
4. Package ID: `com.bondly.app`
5. App nickname: "Bondly Android Production" (optional)
6. Debug signing SHA-1: Skip for now (can add later)
7. Click: "Register app"

**Step 2: Download google-services.json**
1. Firebase will show "Download google-services.json"
2. Click download
3. Save to: `android/app/google-services.json`
4. **Verify file is ignored by git** (already in .gitignore)

**Step 3: Verify File Placement**
```bash
# Verify file exists
ls -la android/app/google-services.json

# Verify file is ignored
git check-ignore -v android/app/google-services.json
```

**Step 4: Regenerate Firebase Options**
```bash
# From project root
flutterfire configure

# Follow prompts:
# - Select project: bondly-app-dev-2026-677e5
# - Select platforms: Android (already selected)
# - Review configuration
# - Apply changes
```

**What This Does:**
- Updates `lib/firebase_options.dart` with new Android configuration
- May update android/build.gradle.kts (but our manual changes should take precedence)
- Ensures Flutter app uses correct Firebase configuration

**Step 5: Verify Firebase Options Update**
```bash
# Check firebase_options.dart was updated
git diff lib/firebase_options.dart
```

Expected changes:
- Android `appId` may change (Firebase assigns new app ID for new package)
- Other fields (apiKey, projectId, etc.) should remain the same

**Step 6: Test Firebase Connection**
```bash
# Run app in debug mode
flutter run

# Check logs for Firebase initialization
# Should see: "Firebase.initializeApp succeeded"
# Should NOT see errors about package ID mismatch
```

**Step 7: Keep Old Registration Until Verified**
- Do NOT delete `com.example.bondly` from Firebase Console yet
- Keep both registrations for at least 1 week
- Verify all Firebase features work with new package ID

**Step 8: Remove Old Registration (After Verification)**
Once verified working for 1+ weeks:
1. Firebase Console → Project Settings → Your apps
2. Find `com.example.bondly`
3. Three-dot menu → "Remove app"
4. Confirm removal

### 5.3 FlutterFire Configuration Regeneration

**Does it need to be regenerated?** YES

**Why:**
- New Android app registration in Firebase has different configuration
- google-services.json is specific to package ID
- firebase_options.dart must match the new Firebase app

**Files That Will Change:**
- `lib/firebase_options.dart` - Android section (lines 53-59)
- Possibly `android/app/build.gradle.kts` - FlutterFire may add google-services plugin (already present)

**Command:**
```bash
flutterfire configure
```

**Expected Output:**
```
✔ Firebase configuration file lib/firebase_options.dart generated successfully with the following Firebase apps:

Platform  Package ID                   App ID
────────  ─────────────────────────  ───────────────────────────────
android   com.bondly.app             1:359983887164:android:XXXXXXXXXXXX

✔ Firebase configuration file android/app/google-services.json generated successfully.
```

**If google-services.json Already Exists:**
- FlutterFire will ask if you want to overwrite
- Answer YES (you just downloaded the new one)
- If it doesn't ask, it detected the file and used it

---

## Task 6: Testing and Verification

### 6.1 Build Verification Commands

**Debug Build (Should Still Work):**
```bash
flutter build apk --debug
```
Expected:
- Build succeeds
- APK signed with debug keystore
- Package ID: `com.bondly.app`

**Release Build (Should Require Signing):**
```bash
flutter build apk --release
```
Expected:
- Build succeeds if `key.properties` exists and is correct
- Build fails with clear error if `key.properties` missing
- APK signed with release keystore
- Package ID: `com.bondly.app`

**Test Missing key.properties:**
```bash
# Temporarily rename key.properties
mv android/key.properties android/key.properties.backup

flutter build apk --release

# Expected error:
# "key.properties not found. Release build requires release signing credentials..."

# Restore file
mv android/key.properties.backup android/key.properties
```

### 6.2 Package ID Verification

**Inspect Debug APK:**
```bash
# Build debug APK
flutter build apk --debug

# Inspect package ID
aapt dump badging build/app/outputs/flutter-apk/app-debug.apk | grep package

# Expected output:
# package: name='com.bondly.app' versionCode='1' versionName='1.0.0'
```

**Inspect Release APK:**
```bash
# Build release APK
flutter build apk --release

# Inspect package ID
aapt dump badging build/app/outputs/flutter-apk/app-release.apk | grep package

# Expected output:
# package: name='com.bondly.app' versionCode='1' versionName='1.0.0'
```

**Verify Signature Difference:**
```bash
# Verify debug APK signature
jarsigner -verify -verbose -certs build/app/outputs/flutter-apk/app-debug.apk

# Verify release APK signature
jarsigner -verify -verbose -certs build/app/outputs/flutter-apk/app-release.apk

# Expected:
# - Debug APK signed by "Android Debug"
# - Release APK signed by "Your Name/Organization" (what you entered during keystore generation)
```

### 6.3 Firebase Connection Verification

**Run App and Check Logs:**
```bash
flutter run
```

**Look for in logs:**
```
Firebase.initializeApp succeeded
```

**Look for errors:**
```
Firebase initialization error
Package ID mismatch
```

**Test Firebase Auth:**
1. Run app on device/emulator
2. Attempt to sign in/up
3. Verify authentication succeeds
4. Check Firebase Console → Authentication → Users
5. Verify new user appears

### 6.4 Installation Test

**Install Both APKs on Same Device:**
```bash
# Install debug APK
adb install build/app/outputs/flutter-apk/app-debug.apk

# Uninstall
adb uninstall com.bondly.app

# Install release APK
adb install build/app/outputs/flutter-apk/app-release.apk
```

**Expected:**
- Both APKs install successfully
- Both have package ID `com.bondly.app`
- Cannot install both simultaneously (same package ID)
- Release APK can replace debug APK

---

## Task 7: Rollback Procedure

### 7.1 Rollback to com.example.bondly

**If issues arise with new package ID:**

**Step 1: Revert Code Changes**
```bash
# Revert build.gradle.kts
git checkout android/app/build.gradle.kts

# Revert MainActivity.kt (move file back)
git checkout android/app/src/main/kotlin/com/example/bondly/MainActivity.kt
# Delete new directory: android/app/src/main/kotlin/com/bondly/

# Revert firebase_options.dart
git checkout lib/firebase_options.dart
```

**Step 2: Restore google-services.json**
- If you have backup of old `google-services.json`, restore it
- Or download from Firebase Console for `com.example.bondly` (still registered)

**Step 3: Clean Build**
```bash
flutter clean
flutter pub get
cd android
./gradlew clean
cd ..
```

**Step 4: Test Rollback**
```bash
flutter build apk --debug
flutter run
```

**Step 5: Verify Old Package ID**
```bash
aapt dump badging build/app/outputs/flutter-apk/app-debug.apk | grep package
# Expected: package: name='com.example.bondly'
```

### 7.2 Rollback Signing Configuration

**If release signing has issues:**

**Option A: Temporarily Use Debug Signing**
```bash
# Edit android/app/build.gradle.kts
# In buildTypes.release, change:
signingConfig = signingConfigs.getByName("release")
# To:
signingConfig = signingConfigs.getByName("debug")

# Rebuild
flutter build apk --release
```

**Option B: Disable Release Builds**
```bash
# Delete key.properties temporarily
mv android/key.properties android/key.properties.disabled

# Only build debug
flutter build apk --debug
```

**Option C: Regenerate Keystore**
```bash
# Delete old keystore
rm android/app/release.keystore

# Generate new keystore (Task 2.1)
# Update key.properties with new passwords
```

---

## Task 8: Risks and Unresolved Questions

### 8.1 Security Risks

| Risk | Severity | Mitigation |
|------|----------|------------|
| Keystore loss | CRITICAL | Two encrypted backups in separate locations |
| Keystore compromise | CRITICAL | Strong passwords, password manager, limited access |
| Password loss | CRITICAL | Password manager with backup/recovery |
| Key.properties committed | HIGH | Already in .gitignore, verify before commit |
| google-services.json committed | MEDIUM | Already in .gitignore, verify before commit |
| Package ID conflict on Play Store | MEDIUM | Search Play Store before launch, choose unique ID |

### 8.2 Operational Risks

| Risk | Severity | Mitigation |
|------|----------|------------|
| Firebase migration breaks auth | MEDIUM | Keep old registration until verified, test thoroughly |
| FlutterFire CLI overwrites manual changes | LOW | Review git diff after flutterfire configure |
| Build fails after changes | LOW | Clear error messages in Gradle config, rollback procedure documented |
| Device installation issues | LOW | Test on physical device before deployment |

### 8.3 Unresolved Questions

**Question 1: Google Play App Signing Decision**
- **Issue:** Need to decide whether to use Google Play App Signing at first upload
- **Impact:** Affects key management and recovery strategy
- **Decision Point:** During first Play Console upload (not during this implementation)
- **Recommendation:** Use Google Play App Signing for better key protection

**Question 2: Debug Signing Certificate SHA-1**
- **Issue:** Firebase Console asks for debug signing SHA-1 (optional)
- **Impact:** Affects Firebase Authentication debug mode
- **Decision:** Can add later if needed, not required for initial setup
- **Command to get SHA-1:** `keytool -list -v -keystore ~/.android/debug.keystore -alias androiddebugkey`

**Question 3: iOS Bundle ID**
- **Issue:** iOS bundle IDs changed to match Android (com.bondly.app)
- **Impact:** Affects future iOS development
- **Decision:** Consistent bundle IDs are good practice, but not critical for Android-only launch
- **Status:** Already planned in firebase_options.dart changes

**Question 4: Version Code and Name**
- **Issue:** Current version is 1.0.0 (versionCode 1)
- **Impact:** Play Store requires versionCode to increase with each release
- **Decision:** Keep as 1.0.0 for initial launch, increment for updates
- **Status:** No changes needed now

---

## Summary of All Actions

### Automated Changes (I Will Implement)

1. **android/app/build.gradle.kts**
   - Change namespace to `com.bondly.app`
   - Change applicationId to `com.bondly.app`
   - Add signingConfigs block (debug and release)
   - Modify buildTypes block (explicit debug and release signing)

2. **android/app/src/main/kotlin/com/example/bondly/MainActivity.kt**
   - Move to `android/app/src/main/kotlin/com/bondly/app/MainActivity.kt`
   - Change package declaration to `com.bondly.app`

3. **lib/firebase_options.dart**
   - Change iOS bundleId to `com.bondly.app` (2 locations)

### Manual Actions (You Will Perform)

1. **Generate Keystore**
   - Run keytool command
   - Store passwords in password manager
   - Create two encrypted backups

2. **Create key.properties**
   - Create file at `android/key.properties`
   - Fill in keystore and key passwords
   - Verify file is ignored by git

3. **Firebase Console**
   - Register new Android app (`com.bondly.app`)
   - Download google-services.json
   - Place at `android/app/google-services.json`
   - Keep old registration until verified

4. **Regenerate Firebase Options**
   - Run `flutterfire configure`
   - Verify firebase_options.dart updated
   - Test Firebase connection

### Verification Commands (You Will Run)

1. Build debug APK: `flutter build apk --debug`
2. Build release APK: `flutter build apk --release`
3. Verify package ID: `aapt dump badging ... | grep package`
4. Verify signatures: `jarsigner -verify ...`
5. Test Firebase: `flutter run` and check logs
6. Test installation: `adb install ...`

---

## Next Steps

**Awaiting your explicit authorization to implement the automated changes.**

**After authorization, I will:**
1. Implement the 3 automated file changes
2. Provide the exact commands for you to run
3. Guide you through each manual action
4. Help you verify each step

**DO NOT proceed with implementation until you send a separate explicit authorization message.**
