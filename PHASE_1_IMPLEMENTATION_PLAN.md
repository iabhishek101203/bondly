# Phase 1 Implementation Plan - Critical Release Configuration

**Status:** PLANNING - Awaiting Approval
**Last Updated:** 2026-12-23
**Objective:** Configure critical release infrastructure for initial launch with limited users

---

## Overview

This plan addresses the 7 critical blockers identified in the audit, prioritizing affordable infrastructure suitable for an initial launch with a limited number of real users (estimated < 100 active users in first month).

**Budget Considerations:**
- PostgreSQL: Free tier available (Supabase, Neon, Railway)
- Firebase: Free Spark plan (sufficient for < 100 users)
- Razorpay: No extra cost (pay-as-you-go, only on transactions)
- Agora: Free tier (10,000 minutes/month)
- Domain: ~$10-15/year
- SSL: Free via Let's Encrypt

**Estimated Monthly Infrastructure Cost:** $0-15 for initial launch

---

## Stage 1: Android Application ID and Keystore

### Task 1.1: Select Permanent Application ID

**Current State:**
- Package ID: `com.example.bondly` (template)
- Firebase configured for: `com.example.bondly`

**Required Decision from You:**
Choose one of the following application ID patterns:

1. **Reverse domain style (recommended):** `com.yourcompany.bondly`
   - Example: `com.voicebond.bondly`, `com.bondlyapp.bondly`
   - Pros: Standard Android convention, clear ownership
   - Cons: Requires owning a domain

2. **Simple name style:** `com.bondly.app`
   - Pros: Simple, no domain required
   - Cons: May conflict if "bondly" is taken

3. **Brand-specific:** `com.yourbrandname`
   - Example: `com.connectvoice`
   - Pros: Unique brand identity
   - Cons: Less descriptive

**Migration Implications:**
- Firebase project must be reconfigured with new package ID
- Existing debug APK will stop working on Firebase
- Firestore rules reference package ID in iOS bundle (no Android impact)
- **No data migration required** (Firebase UID-based, not package-based)

**Files That Would Change:**
1. `android/app/build.gradle.kts` - Line 12 (`namespace = "..."`) and Line 27 (`applicationId = "..."`)
2. `lib/firebase_options.dart` - iOS bundle ID (lines 67, 76) - update to match if using iOS later
3. Firebase Console - Add new Android app with new package ID

**Commands You Will Execute:**
```bash
# After decision, I will provide exact edit commands
# No shell commands needed initially
```

**Security Risks:**
- Low: Package ID is public information
- Risk: If package ID conflicts with existing app on Play Store

**Rollback Strategy:**
- Keep original package ID commented in build.gradle.kts
- Can revert to `com.example.bondly` if issues arise
- Firebase allows multiple Android apps per project

**Tests That Prove Completion:**
1. `flutter build apk --debug` succeeds with new package ID
2. APK inspection shows correct package ID: `aapt dump badging build/app/outputs/flutter-apk/app-debug.apk | grep package`
3. Firebase Console shows new Android app registered

**Decisions Needed:**
- [ ] What application ID do you want to use?
- [ ] Do you own a domain name for reverse-domain style?

---

### Task 1.2: Generate Release Keystore

**Current State:**
- Release builds use debug keystore (line 40 in `android/app/build.gradle.kts`)
- No release keystore exists

**Required External Account/Configuration:**
- None (keystore generated locally)
- Secure storage for keystore file and passwords (not in git)

**Files That Would Change:**
1. `android/app/build.gradle.kts` - Add release signing configuration
2. `android/key.properties` - NEW FILE (contains keystore paths and passwords, **must be in .gitignore**)
3. `android/app/release.keystore` - NEW FILE (the actual keystore, **must be in .gitignore**)
4. `.gitignore` - Ensure keystore and key.properties are ignored

**Commands You Will Execute:**
```bash
# Generate keystore (run in android/ directory)
keytool -genkey -v -keystore app/release.keystore -alias bondly -keyalg RSA -keysize 2048 -validity 10000

# You will be prompted for:
# - Keystore password (min 6 chars)
# - Key password (can be same as keystore password)
# - First/Last name, organization, city, state, country code (2 letters)
# - Store passwords securely (not in code, not in git)
```

**Example build.gradle.kts Changes:**
```kotlin
// Before (lines 36-42):
buildTypes {
    release {
        signingConfig = signingConfigs.getByName("debug")
    }
}

// After:
buildTypes {
    release {
        signingConfig = signingConfigs.getByName("release")
    }
}

// Add before buildTypes:
signingConfigs {
    create("release") {
        storeFile = file(findProperty("RELEASE_STORE_FILE") ?: "release.keystore")
        storePassword = findProperty("RELEASE_STORE_PASSWORD") ?: ""
        keyAlias = findProperty("RELEASE_KEY_ALIAS") ?: ""
        keyPassword = findProperty("RELEASE_KEY_PASSWORD") ?: ""
    }
}
```

**Example key.properties (NEW FILE):**
```properties
RELEASE_STORE_FILE=release.keystore
RELEASE_STORE_PASSWORD=your_keystore_password
RELEASE_KEY_ALIAS=bondly
RELEASE_KEY_PASSWORD=your_key_password
```

**Security Risks:**
- **CRITICAL:** Keystore loss = cannot update app on Play Store
- **CRITICAL:** Keystore compromise = app can be replaced by attacker
- Keystore passwords must never be committed to git
- Keystore file must be backed up securely (multiple locations)

**Rollback Strategy:**
- Keep debug signing as fallback (add debug build type if needed)
- Can revert to debug signing if keystore issues arise
- Original debug keystore is always available

**Tests That Prove Completion:**
1. `flutter build apk --release` succeeds
2. APK is signed with release keystore: `jarsigner -verify -verbose -certs build/app/outputs/flutter-apk/app-release.apk`
3. APK shows different signature than debug APK
4. `key.properties` is in `.gitignore` and not committed

**Decisions Needed:**
- [ ] Who will hold the keystore passwords?
- [ ] Where will keystore backups be stored? (recommend: encrypted USB drive + password manager)
- [ ] Do you want a separate debug build type that still uses debug signing?

---

## Stage 2: API URL Configuration

### Task 2.1: Remove Placeholder API URL Fallback

**Current State:**
- `lib/services/api_service.dart` line 22: `defaultValue: 'http://YOUR_EC2_ELASTIC_IP:8000'`
- If `BONDLY_API_URL` not set at build time, app sends requests to placeholder

**Required External Account/Configuration:**
- Production backend domain (or IP address)
- For initial launch: Can use EC2 free tier, or affordable VPS (~$5/month)

**Files That Would Change:**
1. `lib/services/api_service.dart` - Remove placeholder fallback
2. `android/app/build.gradle.kts` - Add buildConfigField for release builds
3. `lib/main.dart` - Add validation at startup (optional but recommended)

**Proposed Changes:**

**Option A: Build-Time Configuration (Recommended for Release)**
```dart
// lib/services/api_service.dart (lines 20-23)
const String _kBaseUrl = String.fromEnvironment(
  'BONDLY_API_URL',
  defaultValue: '', // CHANGED: Remove placeholder
);

// Add validation:
String get _validatedBaseUrl {
  if (_kBaseUrl.isEmpty) {
    throw StateError('BONDLY_API_URL must be set at build time.');
  }
  return _kBaseUrl;
}
```

```kotlin
// android/app/build.gradle.kts (in defaultConfig block)
buildConfigField("String", "API_URL", "\"https://your-production-domain.com\"")

// For debug builds, you can use:
buildConfigField("String", "API_URL", "\"http://10.0.2.2:8000\"") // Android emulator
```

**Option B: Runtime Configuration (for Development Flexibility)**
Keep environment variable approach but add startup validation:
```dart
// lib/main.dart - in main()
void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // ... Firebase init ...

  // Validate API URL in debug builds
  if (kDebugMode) {
    final apiUrl = String.fromEnvironment('BONDLY_API_URL', defaultValue: '');
    if (apiUrl.isEmpty) {
      debugPrint('WARNING: BONDLY_API_URL not set. Using localhost.');
    }
  }

  runApp(MyApp(firebaseReady: firebaseReady));
}
```

**Commands You Will Execute:**
```bash
# Development (with local backend):
flutter run --dart-define=BONDLY_API_URL=http://10.0.2.2:8000

# Release build (with production URL):
flutter build apk --release \
  --dart-define=BONDLY_API_URL=https://your-production-domain.com
```

**Security Risks:**
- Medium: If HTTPS not configured, credentials sent in cleartext
- Low: API URL is public information
- Risk: Incorrect URL leads to failed API calls

**Rollback Strategy:**
- Keep localhost default for debug builds
- Can temporarily revert placeholder if needed
- Build-time config allows different URLs per build type

**Tests That Prove Completion:**
1. Debug build runs with `--dart-define=BONDLY_API_URL=...`
2. Release build fails without `BONDLY_API_URL` (if validation added)
3. Release build succeeds with production URL
4. Network requests in debug logs show correct URL
5. No requests sent to placeholder host

**Decisions Needed:**
- [ ] What is your production backend domain? (Need to purchase or use subdomain)
- [ ] Do you want build-time configuration (Option A) or runtime configuration (Option B)?
- [ ] For development: Will you run backend locally or on a remote dev server?

---

## Stage 3: PostgreSQL Configuration

### Task 3.1: Select PostgreSQL Hosting

**Affordable Options for Initial Launch (< 100 users):**

| Provider | Free Tier | Paid Tier | Backup | Notes |
|----------|-----------|-----------|--------|-------|
| **Supabase** | 500MB DB, 1GB bandwidth | $25/month (Pro) | Automated | Includes auth, storage, good UI |
| **Neon** | 0.5GB compute, 3GB storage | $19/month | Branching | Modern, branching for dev/staging |
| **Railway** | $5 free credit/month | $5/month | Automated | Simple, includes other services |
| **Render** | 90 days free | $7/month | Automated | Easy deployment |
| **AWS RDS** | 12 months free tier | ~$15/month | Manual snapshots | Full AWS ecosystem |

**Recommendation:** **Neon** or **Supabase** for initial launch
- Neon: Excellent for development (branching), simple DATABASE_URL format
- Supabase: All-in-one (DB + Auth + Storage), good UI

**Required External Account/Configuration:**
- Account with chosen provider
- DATABASE_URL from provider dashboard
- Database migration approval (provider UI or CLI)

**Files That Would Change:**
1. `bondly_backend/.env` - Add `DATABASE_URL` (only in production, not committed)
2. `bondly_backend/.env.example` - Add comment about DATABASE_URL (already present)
3. No code changes needed (PostgreSQL support already implemented)

**Commands You Will Execute:**
```bash
# After setting DATABASE_URL in .env:
cd bondly_backend
python manage.py check
python manage.py makemigrations --check
python manage.py migrate

# Verify PostgreSQL connection:
python manage.py dbshell
# PostgreSQL prompt appears - type \q to exit
```

**Security Risks:**
- **CRITICAL:** DATABASE_URL contains password - must never be committed
- Medium: If database credentials compromised, all financial data at risk
- Risk: Connection string must use SSL (enforced by code)

**Rollback Strategy:**
- Keep SQLite as fallback (remove DATABASE_URL to revert)
- Code already supports SQLite fallback if DATABASE_URL empty
- Can export PostgreSQL data and import to SQLite if needed

**Backup Strategy:**
- **Neon:** Automated backups included, point-in-time recovery
- **Supabase:** Automated backups, 7-day retention
- **Manual backup command:**
  ```bash
  pg_dump $DATABASE_URL > backup_$(date +%Y%m%d).sql
  ```

**Tests That Prove Completion:**
1. `python manage.py check` passes with DATABASE_URL set
2. `python manage.py migrate` applies migrations to PostgreSQL
3. `python manage.py dbshell` connects to PostgreSQL
4. All Django tests pass with PostgreSQL (set TEST_DATABASE_URL if needed)
5. SQLite fallback works when DATABASE_URL removed

**Decisions Needed:**
- [ ] Which PostgreSQL provider do you prefer? (Neon, Supabase, Railway, Render, AWS RDS)
- [ ] Do you want to start with free tier or paid tier from day one?
- [ ] Who will have database admin access?

---

### Task 3.2: Migration and Data Safety

**Current State:**
- Local SQLite database exists (`bondly_backend/db.sqlite3`)
- All migrations applied
- No production data

**Migration Strategy:**
1. **Clean start for production:** No data migration from SQLite needed
2. Apply migrations to fresh PostgreSQL database
3. Keep SQLite for local development

**Commands You Will Execute:**
```bash
# On production server (with DATABASE_URL set):
cd bondly_backend
python manage.py migrate --run-syncdb

# Verify tables created:
python manage.py showmigrations
```

**Data Safety Measures:**
1. **Pre-migration backup:** `pg_dump $DATABASE_URL > pre_migration_backup.sql`
2. **Transaction-safe migrations:** Django migrations are transactional by default
3. **Migration plan approval:** Document each migration before applying

**Rollback Strategy:**
- Django migrations can be reversed: `python manage.py migrate <app> <previous_migration>`
- PostgreSQL point-in-time recovery (if provider supports)
- Restore from pre-migration backup

**Tests That Prove Completion:**
1. All migrations show as `[X]` in `python manage.py showmigrations`
2. `python manage.py check` passes
3. Django admin accessible with superuser
4. Can create test user via admin

**Decisions Needed:**
- [ ] Any pre-seeded data needed? (admin user, token packages, gift catalog)
- [ ] Who approves migration execution on production?

---

## Stage 4: Firebase Production Configuration

### Task 4.1: Firebase Project Setup

**Current State:**
- Firebase project exists: `bondly-app-dev-2026-677e5`
- Android app configured for: `com.example.bondly`
- Firestore rules defined but deployment status unknown
- Service account configuration incomplete

**Required External Account/Configuration:**
- Firebase Console access
- Firebase Admin SDK service account JSON file
- Production Android app registration (with new package ID from Stage 1)

**Files That Would Change:**
1. `lib/firebase_options.dart` - Update with new package ID configuration
2. `bondly_backend/.env` - Add `FIREBASE_CREDENTIALS_PATH` or individual `FIREBASE_*` vars
3. `bondly_backend/secrets/firebase-service-account.json` - NEW FILE (service account credentials, **must be in .gitignore**)
4. Firestore rules - Deploy via Firebase CLI

**Commands You Will Execute:**
```bash
# Install Firebase CLI (if not installed):
npm install -g firebase-tools

# Login to Firebase:
firebase login

# Deploy Firestore rules:
firebase deploy --only firestore:rules

# Verify backend can initialize Firebase:
cd bondly_backend
python manage.py shell
>>> from apps.users.authentication import _get_firebase_app
>>> _get_firebase_app()
# Should succeed without error
```

**Security Risks:**
- **CRITICAL:** Service account JSON has full project access - must never be committed
- **CRITICAL:** Service account compromise = full Firebase access
- Medium: Firestore rules incorrectly deployed = data leak
- Risk: Firebase project deletion = total data loss

**Rollback Strategy:**
- Keep previous Firestore rules version in git
- Firebase CLI allows rollback: `firebase deploy --only firestore:rules --rules firestore.rules.previous`
- Service account can be disabled in Firebase Console

**Tests That Prove Completion:**
1. `firebase deploy --only firestore:rules` succeeds
2. Firebase Console shows deployed rules
3. Backend can initialize Firebase Admin SDK
4. Flutter app can authenticate with Firebase
5. Firestore writes protected by rules (test with client)

**Decisions Needed:**
- [ ] Will you use the existing Firebase project or create a new production project?
- [ ] Who will have Firebase project owner access?
- [ ] Where will service account JSON be stored? (recommend: server environment only)

---

### Task 4.2: Firestore Rules Deployment

**Current State:**
- Rules defined in `firestore.rules`
- Deployment status unknown

**Files That Would Change:**
1. `firestore.rules` - Review and potentially update for production

**Commands You Will Execute:**
```bash
# Deploy rules:
firebase deploy --only firestore:rules

# Test rules (optional):
firebase firestore:test
```

**Security Considerations:**
- Current rules protect financial fields ✓
- Current rules protect KYC requests ✓
- Review rules ensure new package ID has correct access

**Tests That Prove Completion:**
1. Firebase Console shows deployed rules match local file
2. Test writes to protected collections fail from client
3. Test writes to allowed collections succeed from authenticated client

**Decisions Needed:**
- [ ] Any rule changes needed for production? (Current rules appear appropriate)

---

## Stage 5: Razorpay Sandbox Testing

### Task 5.1: Razorpay Test Mode Configuration

**Current State:**
- Razorpay integration code complete
- Test credentials not configured
- No sandbox payment performed

**Required External Account/Configuration:**
- Razorpay account (test mode is free)
- Test API Key ID and Key Secret from Razorpay Dashboard
- Test webhook secret (for webhook testing)

**Files That Would Change:**
1. `bondly_backend/.env` - Add `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`
2. No code changes needed

**Commands You Will Execute:**
```bash
# Set environment variables in .env:
RAZORPAY_KEY_ID=rzp_test_XXXXXXXXXXXX
RAZORPAY_KEY_SECRET=your_test_secret
RAZORPAY_WEBHOOK_SECRET=your_webhook_secret

# Test Razorpay connection:
cd bondly_backend
python manage.py shell
>>> from apps.payments.views import _get_razorpay_client
>>> client = _get_razorpay_client()
>>> client.orders.all({'count': 1})
# Should return empty list or recent orders
```

**Security Risks:**
- **CRITICAL:** Key Secret must never be committed
- **CRITICAL:** Webhook secret must never be committed
- Low: Test mode only - no real money at risk
- Risk: Test credentials accidentally used in production

**Rollback Strategy:**
- Can remove Razorpay credentials to disable payments
- Test mode cannot process real payments
- Can delete test orders via Razorpay Dashboard

**Sandbox Test Plan:**
1. Create test order via backend API
2. Complete test payment via Razorpay test checkout
3. Verify webhook receives payment.captured event
4. Verify tokens credited to wallet
5. Verify payment history shows completed payment
6. Test failed payment scenario
7. Test duplicate payment scenario

**Tests That Prove Completion:**
1. Backend can create Razorpay order
2. Flutter can open Razorpay checkout
3. Test payment completes successfully
4. Webhook receives and processes payment.captured
5. Wallet balance increases by correct amount
6. Payment history shows transaction
7. Idempotency prevents duplicate credits

**Decisions Needed:**
- [ ] Do you have a Razorpay test account?
- [ ] How will you test webhook delivery? (localtunnel, ngrok, or test server)
- [ ] What test payment amounts should be used? (recommend: ₹1, ₹10, ₹100)

---

## Stage 6: Agora Two-Device Testing

### Task 6.1: Agora Credentials Configuration

**Current State:**
- Agora integration code complete
- Credentials not configured
- No real device testing performed

**Required External Account/Configuration:**
- Agora account (free tier: 10,000 minutes/month)
- App ID and App Certificate from Agora Console
- Customer Key and Customer Secret for callback verification

**Files That Would Change:**
1. `bondly_backend/.env` - Add `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE`, `AGORA_CUSTOMER_KEY`, `AGORA_CUSTOMER_SECRET`
2. No code changes needed

**Commands You Will Execute:**
```bash
# Set environment variables in .env:
AGORA_APP_ID=your_agora_app_id
AGORA_APP_CERTIFICATE=your_agora_app_certificate
AGORA_CUSTOMER_KEY=your_customer_key
AGORA_CUSTOMER_SECRET=your_customer_secret

# Test Agora token generation:
cd bondly_backend
python manage.py shell
>>> from apps.calls.agora_token import build_rtc_token
>>> token = build_rtc_token('test_channel', 12345, role='publisher')
# Should return token string without error
```

**Security Risks:**
- **CRITICAL:** App Certificate must never be exposed to client (already protected - only used server-side)
- **CRITICAL:** Customer Secret must never be committed
- Low: App ID is public
- Risk: Credential misuse could exhaust free tier minutes

**Rollback Strategy:**
- Can remove Agora credentials to disable calling
- Free tier has hard limit (no overage charges)
- Can disable project in Agora Console

**Two-Device Test Plan:**
1. Install debug APK on two Android devices
2. Log in as two different users (Speaker and Listener)
3. Speaker initiates call to Listener
4. Listener receives call notification
5. Both users join call
6. Verify audio connection (can hear each other)
7. End call from one device
8. Verify call ends on both devices
9. Verify call duration recorded in backend
10. Verify callback received by backend (if configured)

**Tests That Prove Completion:**
1. Backend generates Agora tokens
2. Flutter app joins Agora channel
3. Audio connection established between devices
4. Call duration matches actual call time
5. Call ends cleanly on both devices
6. Backend records call session
7. Callback signature verification works (if configured)

**Decisions Needed:**
- [ ] Do you have an Agora account?
- [ ] Do you have two Android devices available for testing?
- [ ] Will you configure Agora callbacks for testing, or test without callbacks first?

---

## Stage 7: Integration Testing

### Task 7.1: End-to-End Integration Test

**Required:**
- All previous stages completed
- Test environment deployed (or local with all services)

**Test Scenario:**
1. New user signs up via Firebase Auth
2. User completes KYC (if speaker)
3. User purchases tokens via Razorpay (test mode)
4. User joins live room as listener
5. User sends gift to speaker
6. Speaker initiates call to listener
7. Call completes
8. Speaker requests withdrawal

**Tests That Prove Completion:**
1. User can authenticate with backend
2. Wallet reflects token purchase
3. Gift transaction recorded
4. Call session recorded
5. Withdrawal request created
6. All data visible in Django admin

**Decisions Needed:**
- [ ] Do you want a staged test environment, or test directly in production after all configuration?

---

## Summary of All Decisions Needed

### Before Stage 1 (Android):
- [ ] What application ID do you want to use?
- [ ] Do you own a domain name for reverse-domain style?
- [ ] Who will hold the keystore passwords?
- [ ] Where will keystore backups be stored?
- [ ] Do you want a separate debug build type?

### Before Stage 2 (API URL):
- [ ] What is your production backend domain?
- [ ] Build-time or runtime configuration?
- [ ] Local or remote development backend?

### Before Stage 3 (PostgreSQL):
- [ ] Which PostgreSQL provider?
- [ ] Free tier or paid tier from day one?
- [ ] Who will have database admin access?
- [ ] Any pre-seeded data needed?
- [ ] Who approves migration execution?

### Before Stage 4 (Firebase):
- [ ] Use existing project or create new production project?
- [ ] Who will have Firebase project owner access?
- [ ] Where will service account JSON be stored?
- [ ] Any Firestore rule changes needed?

### Before Stage 5 (Razorpay):
- [ ] Do you have a Razorpay test account?
- [ ] How will you test webhook delivery?
- [ ] What test payment amounts?

### Before Stage 6 (Agora):
- [ ] Do you have an Agora account?
- [ ] Do you have two Android devices?
- [ ] Configure callbacks or test without?

### Before Stage 7 (Integration):
- [ ] Staged test environment or direct production test?

---

## Next Steps

**Awaiting your approval to proceed with:**
1. Review and approve Stage 1 (Android configuration)
2. Provide decisions for Stage 1
3. After Stage 1 completion, review Stage 2, and so on

**IMPORTANT:** No code modifications will be made until you explicitly approve each stage.
