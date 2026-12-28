# Bondly Initial Audit Report

**Audit Date:** 2026-12-23
**Auditor:** Devin (Read-Only Audit)
**Branch:** checkpoint/bondly-django-flutter
**Latest Commit:** abbea8b checkpoint: preserve Bondly production implementation

---

## 1. Executive Summary

Bondly is a Flutter + Django REST Framework application for audio calling and monetized speaker interactions. The project has substantial core implementation with strong internal test coverage (143 Django tests passing, 32 Flutter tests passing). The architecture appropriately separates concerns: Django handles financial transactions and business logic, Firebase handles authentication and real-time data, while external integrations (Agora, Razorpay) are properly structured.

**Current Status: INTERNAL TEST READY**

The application is NOT production-ready. Critical blockers include:
- Android release signing not configured (using debug keys)
- Placeholder API base URL
- Template package ID (com.example.bondly)
- External integrations not verified (Firebase, Razorpay, Agora)
- Missing production infrastructure (PostgreSQL, backups, monitoring)
- Missing compliance features (account deletion, reporting/blocking, legal pages)

**Call Billing Status:** DISABLED (`CALL_BILLING_ENABLED=False` in settings)

---

## 2. Repository State

### Git Status
- **Branch:** checkpoint/bondly-django-flutter
- **Latest Commit:** abbea8b - "checkpoint: preserve Bondly production implementation"
- **Working Tree:** Clean (no uncommitted changes)
- **Uncommitted Changes:** None

### Project Structure
```
bondly/
├── android/                    # Android native code (debug signing, template package ID)
├── bondly_backend/            # Django 5.2 backend
│   ├── apps/
│   │   ├── users/             # User models, Firebase auth
│   │   ├── wallet/            # Wallet ledger, transactions
│   │   ├── calls/             # Agora integration, call billing
│   │   ├── payments/          # Razorpay integration
│   │   ├── withdrawals/       # Withdrawal workflow
│   │   ├── kyc/               # KYC verification
│   │   └── rooms/             # Room audit records
│   ├── .env                   # Environment configuration (contains secrets)
│   ├── .env.example           # Environment template
│   ├── db.sqlite3             # Local SQLite database
│   └── requirements.txt       # Python dependencies
├── lib/                       # Flutter/Dart code
│   ├── screens/               # UI screens (listener, speaker)
│   ├── services/              # API service, Firestore service
│   ├── models/                # Data models
│   └── firebase_options.dart  # Firebase configuration
├── firestore.rules            # Firestore security rules
├── pubspec.yaml               # Flutter dependencies
└── Various previous reports   # BONDLY_*.md files
```

---

## 3. Current Architecture

### Backend (Django 5.2 + DRF)
- **Database:** SQLite (local), PostgreSQL (production supported via DATABASE_URL)
- **Authentication:** Firebase ID token verification via Firebase Admin SDK
- **Financial Authority:** Django wallet ledger with row locking and idempotency
- **API Framework:** Django REST Framework with custom Firebase authentication
- **Dependencies:** firebase-admin, razorpay, agora-token-builder, djangorestframework, django-cors-headers, gunicorn, whitenoise, psycopg2-binary

### Frontend (Flutter)
- **Platform:** Android (primary target)
- **Authentication:** Firebase Auth client SDK
- **Real-time:** Cloud Firestore
- **Calling:** Agora RTC SDK
- **Payments:** Razorpay Flutter SDK
- **Networking:** HTTP client with Firebase bearer token attachment

### Data Architecture
- **Firebase Auth:** Identity source of truth
- **Firestore:** Real-time application data (rooms, chat, online status)
- **Django DB:** Transactional financial data, audit records, KYC, withdrawals

---

## 4. Features Working Correctly

### Backend Features (Verified via Tests)
1. **User Authentication**
   - Firebase ID token verification
   - Automatic BondlyUser creation/sync
   - Role protection (listener/speaker)
   - Speaker application workflow

2. **Wallet System**
   - Wallet ledger with row locking
   - Idempotent operations
   - Transaction history
   - Balance validation (non-negative constraints)
   - 70/30 speaker/platform split

3. **Payments (Razorpay)**
   - Server-side order creation from catalog
   - HMAC signature verification
   - Webhook replay protection
   - Duplicate payment ID protection
   - Payment status tracking

4. **Withdrawals**
   - Earning balance reservation
   - KYC approval requirement
   - Bank details validation
   - Admin processing workflow
   - Refund on failure

5. **Calls (Agora)**
   - Server-generated RTC tokens
   - Call session tracking
   - Signature verification for callbacks
   - Server-side duration calculation
   - Idempotent call settlement
   - **Billing disabled by default**

6. **KYC**
   - Submission workflow
   - Admin approval/rejection
   - Status mirroring to user record
   - Bank details validation

7. **Daily Rewards**
   - Streak calculation
   - Duplicate claim prevention
   - Token crediting via wallet service

8. **Rooms**
   - Room creation audit
   - Host ownership verification
   - Financial field protection

### Frontend Features (Verified via Tests)
1. **Authentication**
   - Firebase initialization with error handling
   - Bearer token attachment
   - Token refresh on 401

2. **Wallet**
   - Wallet retrieval
   - Transaction history display
   - Balance refresh

3. **Payments**
   - Razorpay checkout integration
   - Server-side verification
   - Idempotency key generation

4. **Daily Rewards**
   - Status display
   - Claim workflow
   - Streak display

5. **KYC**
   - Status checking
   - Submission form
   - Withdrawal gate logic

6. **API Service**
   - Consistent error handling
   - 30-second timeouts
   - Token refresh retry

---

## 5. Features Partially Implemented

### 1. Gift Publication Reconciliation
**Severity:** MEDIUM
**Location:** `bondly_backend/apps/wallet/views.py`, `bondly_backend/apps/wallet/services.py`

**Issue:** Gift ledger operations have `firestore_published=False` flag. If Firestore publication fails, the Django ledger commit remains intact and retries can occur. However, there is no scheduled reconciliation worker or Django admin outbox view to enumerate and retry stuck publications.

**Recommended Fix:** Add a scheduled reconciliation task or Django admin action that enumerates operations with `firestore_published=False` and retries publication.

### 2. Platform Commission Reporting
**Severity:** MEDIUM
**Location:** `bondly_backend/apps/wallet/services.py`, `bondly_backend/apps/wallet/constants.py`

**Issue:** Platform commission is stored in `WalletOperation.metadata['platform_commission']` but there is no separate platform wallet or reconciliation report for finance staff to reconcile gross revenue, speaker earnings, and platform commission.

**Recommended Fix:** Add an auditable reconciliation/report endpoint or periodic ledger report that aggregates platform commission.

### 3. Firestore Room Participant Counters
**Severity:** MEDIUM
**Location:** `lib/services/firestore_service.dart`

**Issue:** `joinRoom` and `leaveRoom` increment/decrement a Firestore field without a transaction or non-negative guard. This can lead to inconsistency under duplicate leave, reconnect, and concurrent updates.

**Recommended Fix:** Use a transactional participant-membership subcollection or transactional increments with a non-negative guard.

### 4. API Rate Limiting
**Severity:** MEDIUM
**Location:** `bondly_backend/bondly_backend/settings.py`

**Issue:** No DRF throttle configuration exists. Authentication, gift, payment, withdrawal, and webhook routes lack abuse controls.

**Recommended Fix:** Configure scoped throttles using DRF throttling classes and infrastructure-level limits.

### 5. Logging and Monitoring
**Severity:** MEDIUM
**Location:** `bondly_backend/bondly_backend/settings.py`, `bondly_backend/gunicorn.conf.py`

**Issue:** Only console logging and basic Gunicorn access/error logs exist. No external log aggregation, metrics, alerting, or structured audit sink is configured.

**Recommended Fix:** Configure centralized logs (e.g., CloudWatch, Datadog, Sentry), metrics, uptime checks, error tracing, and alerts.

---

## 6. Features Not Implemented

### 1. Account Deletion
**Severity:** HIGH
**Location:** Not implemented

**Issue:** No application or Django account-deletion endpoint or deletion UI exists. Users cannot request deletion.

**Recommended Fix:** Implement a policy-reviewed account-deletion workflow and external-data cleanup process (Firebase, Firestore, Django ledger). Requires product/legal decisions.

### 2. User Reporting and Blocking
**Severity:** HIGH
**Location:** Not implemented

**Issue:** No reporting or blocking workflow exists in Flutter or Django.

**Recommended Fix:** Implement report/block backend and UI workflows with moderation/audit records.

### 3. Privacy, Terms, and Support
**Severity:** HIGH
**Location:** `lib/screens/landing_screen.dart` mentions terms/privacy but provides no working destination

**Issue:** No support/help workflow or policies exist. Legal destinations are not linked.

**Recommended Fix:** Publish legal documents (privacy policy, terms, community guidelines) and link them from the app. Professional legal review recommended.

### 4. Database Backups
**Severity:** HIGH
**Location:** Not implemented

**Issue:** No backup, restore, or PITR procedure is implemented in the repository.

**Recommended Fix:** Configure provider backups/PITR for PostgreSQL and document restore procedures. External infrastructure work required.

---

## 7. Confirmed Bugs

**No confirmed bugs found in the current codebase.** All 143 Django tests pass and 32 Flutter tests pass. The previous production readiness audit identified configuration and operational issues, not functional bugs.

---

## 8. Security Vulnerabilities

### Positive Security Findings
1. Django is the financial authority for balances and operations
2. Firebase UID and identity are derived from verified ID tokens
3. Firestore rules deny financial collections and protect wallet/role fields
4. Room creation is tied to the authenticated Firebase UID
5. Gift, withdrawal, and payment operations use server-side catalog values
6. Client duration and token fields are excluded from call billing
7. Admin withdrawal and KYC actions record reviewer identity/timestamps
8. HTTPS/security settings are code-supported in production mode
9. Wallet operations use row locking and unique idempotency keys
10. PositiveBigIntegerField and database constraints prevent negative ledger balances

### Security Risks

| Severity | Path | Issue | Risk |
|----------|------|-------|------|
| HIGH | `android/app/build.gradle.kts` | Debug signing for release builds | App update/signature risk, unable to release to Play Store |
| HIGH | `lib/services/api_service.dart` | Placeholder base URL fallback (`http://YOUR_EC2_ELASTIC_IP:8000`) | Misrouting or failed API connectivity in production builds |
| HIGH | `bondly_backend/bondly_backend/settings.py` | No DRF throttling | Brute force and API abuse |
| MEDIUM | `firestore.rules` | Participant field unrestricted beyond only participant updates | Room count inconsistency |
| MEDIUM | `bondly_backend/apps/calls/views.py` | No external callback device verification | Call evidence unconfirmed without physical device testing |
| MEDIUM | `bondly_backend/apps/payments/views.py` | Independent Gateway fetch absent; credentials will fail closed | Payment integration unavailable until credentials configured |

---

## 9. Missing Environment Variables or Configuration

**Names only - values never exposed:**

### Required for Production
1. `SECRET_KEY` - Django secret key (currently using default insecure placeholder in dev)
2. `ALLOWED_HOSTS` - Production domain(s)
3. `CSRF_TRUSTED_ORIGINS` - CSRF trusted origins
4. `DATABASE_URL` - PostgreSQL connection string (required for production)
5. `FIREBASE_CREDENTIALS_PATH` or individual `FIREBASE_*` vars - Firebase Admin SDK credentials
6. `AGORA_APP_ID` - Agora application ID
7. `AGORA_APP_CERTIFICATE` - Agora application certificate
8. `AGORA_CUSTOMER_KEY` - Agora customer key for callback signatures
9. `AGORA_CUSTOMER_SECRET` - Agora customer secret for callback signatures
10. `RAZORPAY_KEY_ID` - Razorpay public key
11. `RAZORPAY_KEY_SECRET` - Razorpay secret key
12. `RAZORPAY_WEBHOOK_SECRET` - Razorpay webhook secret
13. `PERSONA_API_KEY` - Persona KYC API key (if using Persona)
14. `PERSONA_TEMPLATE_ID` - Persona KYC template ID (if using Persona)

### Optional / Feature-Specific
15. `WALLET_SIGNUP_BONUS_FROM` - ISO-8601 timestamp to enable signup bonus
16. `WALLET_SIGNUP_BONUS_TOKENS` - Signup bonus token amount
17. `CALL_BILLING_ENABLED` - Enable call billing (currently False, must remain False until approved)
18. `CALL_AUDIO_TOKENS_PER_MIN` - Audio call rate (default 10)
19. `CALL_VIDEO_TOKENS_PER_MIN` - Video call rate (default 20)
20. `CORS_ALLOWED_ORIGINS` - CORS allowed origins
21. `REQUIRE_POSTGRES` - Force PostgreSQL (for production deployments)
22. `SECURE_SSL_REDIRECT` - HTTPS redirect (production)
23. `SECURE_HSTS_SECONDS` - HSTS seconds (production)

---

## 10. External Service Setup Still Required

### Firebase
- **Status:** Configuration exists in code but not externally verified
- **Required:**
  - Production Firebase project setup
  - Android app registration with correct package ID
  - Firestore rules deployment
  - Firebase service account credentials for backend
  - Firebase Auth provider configuration
  - Real network/DNS/API base URL verification

### Razorpay
- **Status:** Code implementation complete, sandbox not tested
- **Required:**
  - Razorpay Test credentials
  - Razorpay webhook configuration
  - Sandbox payment verification
  - Production credentials (for launch)

### Agora
- **Status:** Code implementation complete, not tested on real devices
- **Required:**
  - Agora App ID and App Certificate
  - Agora Customer Secret for callback signatures
  - Notification callback HTTPS route configuration
  - Correct callback event delivery verification
  - Two Android devices or emulator + physical device
  - Real microphone and RTC network testing
  - Independent call duration and settlement verification

### PostgreSQL
- **Status:** Code supports PostgreSQL, not configured
- **Required:**
  - PostgreSQL database instance
  - Migration application and approval
  - Backup/PITR configuration
  - Connection string configuration

### Infrastructure
- **Status:** Examples exist, no production setup
- **Required:**
  - Production domain and HTTPS certificate
  - Static/media storage policy
  - Log aggregation and alerts
  - Health probe/load balancer integration
  - Secret manager or environment ownership
  - Rate limiting and DDoS protection
  - Deployment process and rollback
  - Process restart/worker health verification

---

## 11. Test Results

### Backend Tests
```
Command: python manage.py test
Result: PASS - 143 tests passed, 1 skipped
Command: python manage.py check
Result: PASS - System check identified no issues
Command: python manage.py makemigrations --check
Result: PASS - No changes detected
```

### Frontend Tests
```
Command: flutter analyze
Result: PASS - No issues found (ran in 115.5s)
Command: flutter test
Result: PASS - 32 tests passed
```

### Migration Status
All migrations applied:
- users: 0001_initial, 0002_bondlyuser_speaker_application_status
- wallet: 0001_initial, 0002_alter_walletoperation_kind
- calls: 0001_initial, 0002_callsession_billing_status..., 0003_agora_call_evidence
- payments: 0001_initial, 0002_razorpay_webhook_event_cancelled_status
- withdrawals: 0001_initial, 0002_withdrawal_account_holder_name
- kyc: 0001_initial, 0002_kycrequest_account_holder_name
- rooms: 0001_initial

---

## 12. Production Deployment Blockers

### Critical Blockers
1. **Android Release Signing** - Debug keys used for release builds
2. **Package ID** - Template ID `com.example.bondly` not production-ready
3. **API Base URL** - Placeholder fallback will misroute production traffic
4. **PostgreSQL Database** - Not configured, required for production
5. **Firebase Production Setup** - Not externally verified
6. **Razorpay Sandbox Testing** - Not tested with real credentials
7. **Agora Real Device Testing** - No two-device call performed
8. **Database Backups** - No backup/restore procedure
9. **Monitoring/Alerting** - No centralized logging or metrics
10. **Account Deletion** - Not implemented (legal requirement)
11. **User Reporting/Blocking** - Not implemented (safety requirement)
12. **Legal Pages** - Privacy policy, terms, community guidelines not published

### High-Priority Blockers
1. **Secrets Management** - Production secrets not configured
2. **HTTPS/SSL** - Certificate and domain configuration
3. **Rate Limiting** - No API abuse controls
4. **Firestore Rules Deployment** - Not verified in production
5. **Health Checks** - Load balancer integration not configured
6. **Deployment Process** - No documented deployment/rollback procedure

### Medium-Priority Blockers
1. **Gift Publication Reconciliation** - No retry mechanism for failed Firestore writes
2. **Platform Commission Reporting** - No finance reconciliation tool
3. **Participant Counter Consistency** - Non-transactional Firestore updates
4. **Support/Help Workflow** - No user support path

---

## 13. Prioritized Action Plan

### Phase 1: Critical Release Configuration (Must Complete Before Launch)
1. **Generate Release Keystore** - Create protected release keystore, configure release signing in `android/app/build.gradle.kts`
2. **Set Production Package ID** - Choose and register unique package ID, update Android config and Firebase
3. **Configure Production API URL** - Remove placeholder fallback, require build-time URL or environment variable
4. **Set Up PostgreSQL** - Configure production database, apply migrations, test backup/restore
5. **Configure Production Secrets** - Set all required environment variables securely
6. **Set Up Firebase Production** - Configure Firebase project, deploy Firestore rules, verify service account
7. **Test Razorpay Sandbox** - Perform real sandbox payment test with test credentials
8. **Test Agora on Real Devices** - Perform two-device call test, verify callback delivery

### Phase 2: Compliance and Safety (Must Complete Before Launch)
1. **Implement Account Deletion** - Design and implement GDPR-compliant deletion workflow
2. **Implement User Reporting/Blocking** - Add moderation tools and UI
3. **Publish Legal Documents** - Create and link privacy policy, terms, community guidelines
4. **Add Support/Help Path** - Implement user support contact or FAQ
5. **Configure Monitoring** - Set up centralized logging, metrics, and alerts
6. **Configure Rate Limiting** - Add DRF throttling classes
7. **Set Up Database Backups** - Configure automated backups and document restore

### Phase 3: Infrastructure Hardening (Before Scale)
1. **Configure HTTPS/SSL** - Set up SSL certificate and HTTPS redirect
2. **Set Up Health Checks** - Configure load balancer health probes
3. **Document Deployment Process** - Create deployment and rollback procedures
4. **Add Gift Publication Reconciliation** - Implement retry mechanism for failed Firestore writes
5. **Add Platform Commission Reporting** - Create finance reconciliation tool
6. **Fix Participant Counter Consistency** - Use transactional Firestore updates

### Phase 4: Call Billing Approval (After Launch)
1. **DO NOT ENABLE CALL BILLING** - Keep `CALL_BILLING_ENABLED=False` until:
   - Product pricing is formally approved
   - End-to-end call billing is verified on production
   - Balance/termination policy is reviewed
   - Legal and tax implications are assessed

---

## 14. Business Rules (Preserved)

The following business rules are implemented and must be preserved:

### Financial Rules
- **Token-to-INR:** 1 token = ₹0.50
- **Speaker Revenue Share:** 70% (floor rounding)
- **Platform Share:** 30% (remainder)
- **Minimum Withdrawal:** 1000 tokens (₹500.00)
- **Daily Reward Base:** 10 tokens
- **Daily Reward Bonus:** +25 tokens every 3rd day of streak

### Payment Rules
- Server-side pricing from catalog (no client amounts)
- HMAC signature verification required
- Webhook replay protection
- Duplicate payment ID protection

### Call Billing Rules
- **DISABLED** by default (`CALL_BILLING_ENABLED=False`)
- Server-side duration calculation (client values ignored)
- Per-minute pricing: Audio=10 tokens, Video=20 tokens
- Partial charging when balance insufficient (when enabled)

### Withdrawal Rules
- KYC approval required
- Minimum 1000 tokens
- Bank details from approved KYC record
- Manual admin review
- Refund on failure

---

## 15. Conclusion

Bondly has a solid architectural foundation with strong internal test coverage. The core financial, authentication, and integration logic is well-implemented with appropriate security measures. However, the application is not production-ready due to:

1. **Release Configuration Issues** - Debug signing, template package ID, placeholder API URL
2. **External Integration Verification** - Firebase, Razorpay, Agora not tested in production
3. **Infrastructure Gaps** - No PostgreSQL, backups, monitoring, or deployment process
4. **Compliance Gaps** - No account deletion, reporting/blocking, or legal pages

**Recommendation:** Complete Phase 1 and Phase 2 action items before any production launch. Do not enable call billing until explicit approval and end-to-end verification.

---

**Audit Completed:** 2026-12-23
**Next Step:** Await user approval of action plan before making any code changes.
