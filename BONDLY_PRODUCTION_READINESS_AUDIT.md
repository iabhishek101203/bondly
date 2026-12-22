# Bondly Comprehensive Production Readiness Audit

**Audit date:** 2026-12-19

**Scope:** Read-only code and configuration audit. No application code was
modified, no migration was applied, no external payment or withdrawal was
performed, no deployment occurred, and `CALL_BILLING_ENABLED` was not changed.

## 1. Executive summary

Bondly has substantial core implementation for authentication, wallet
accounting, gifts, payments, withdrawals, KYC, rooms and calls. Automated local
validation is strong: 143 Django tests pass with 1 skipped; Django system and
migration checks pass; Flutter analysis passes; 32 Flutter tests pass.

The project is not production-ready. External integrations and production
operations remain unverified, the Android release configuration still uses
debug signing and the template package ID, the API base URL still has a
placeholder fallback, and user reporting/blocking/account deletion workflows
are missing.

**Final verdict: INTERNAL TEST READY**

Core implementation exists and is internally tested, but Firebase, Firestore,
Razorpay, Agora callbacks, PostgreSQL, physical Android devices and release
operations remain integration/production blockers.

## 2. Architecture assessment

The implementation follows a generally appropriate split:

- Django owns wallet balances, payment credits, withdrawal reservations,
  KYC/role state and call billing calculations.
- Firebase Authentication supplies verified identity to Django.
- Firestore supplies real-time rooms, chat, participant and gift presentation
  data.
- Razorpay is the external token purchase provider.
- Agora is the external RTC provider.
- PostgreSQL is supported by configuration but SQLite remains the local fallback.

This is the correct high-level architecture. The principal release gap is
operational and integration verification rather than a wholesale application
rewrite.

## 3. Completed and verified features

### Backend

- Firebase bearer-token authentication and Django user synchronization.
- Listener/speaker role protection.
- Wallet ledger operations with row locking and idempotency.
- Gift debit/credit split and Firestore publication retry handling.
- Razorpay order creation from a server catalog.
- Razorpay signature, capture, amount and currency verification.
- Duplicate Razorpay payment/event replay protection.
- KYC submission and manual admin approval.
- Manual withdrawal reservation, processing, completion and refund states.
- Daily reward claim locking.
- Room host ownership checks and client financial-field rejection.
- Signed Agora callback handling and replay records.
- Server-derived call duration and call settlement idempotency.
- Call billing remains disabled in configuration.

### Flutter

- Firebase initialization with a configuration failure screen.
- Bearer-token attachment and one forced-token refresh after a 401.
- 30-second network timeouts.
- Profile loading and profile-name editing.
- Wallet retrieval and refresh.
- Gift idempotency key reuse.
- Native Razorpay checkout flow and backend verification.
- Daily reward status and claim flows.
- KYC status and submission.
- Withdrawal request/history.
- Audio-room UI and Agora call UI.

### Android

- Debug APK artifact exists.
- Internet, RECORD_AUDIO and CAMERA permissions are in the merged manifest.
- Target SDK is 36 and minimum SDK is 24.
- AGP 8.9.1 and Gradle 8.12 are configured.
- NDK 27.0.12077973 is repaired and available.

## 4. Incomplete or placeholder features

### API URL placeholder

**Severity:** HIGH

**Exact paths:**

- `lib/services/api_service.dart`
- `bondly_backend/README.md`

**Evidence:** `_kBaseUrl` falls back to
`http://YOUR_EC2_ELASTIC_IP:8000`.

**Current behavior:** A build not supplied with `BONDLY_API_URL` sends real
API requests to a placeholder host.

**Expected behavior:** A production build must require a valid HTTPS URL or
fail closed with an installation/build-time validation error.

**Recommended action:** Remove the placeholder fallback or require an explicit
build definition for device and release builds. External configuration is needed.

### Android release signing

**Severity:** CRITICAL

**Exact paths:**

- `android/app/build.gradle.kts`
- `android/local.properties`

**Evidence:** Release signing is explicitly configured to use the debug
signing key.

**Expected behavior:** Release builds must use a protected release keystore
and release-only signing configuration.

**Recommended action:** Generate a release keystore outside source control,
store credentials securely and configure a release signing product. External
action is required.

### Package ID

**Severity:** HIGH

**Exact path:** `android/app/build.gradle.kts`

**Evidence:** Application ID is `com.example.bondly`.

**Expected behavior:** The release package ID should be a unique reserved
identifier registered with Firebase and Google Play.

**Recommended action:** Choose, register and consistently configure the final
package ID. External Firebase/Google Play configuration is required.

### Account deletion

**Severity:** HIGH

**Evidence:** No application or Django account-deletion endpoint or deletion UI
was found.

**Expected behavior:** Users should be able to request deletion and the system
must define retention, financial ledger, Firebase and Firestore deletion behavior.

**Recommended action:** Implement a policy-reviewed account-deletion workflow
and external-data cleanup process. This requires product/legal decisions.

### User reporting and blocking

**Severity:** HIGH

**Evidence:** No reporting or blocking workflow was found in Flutter or Django.

**Expected behavior:** A launch platform should provide reporting and blocking
records or at least a support escalation path.

**Recommended action:** Implement report/block backend and UI workflows with
moderation/audit records.

### Privacy, terms and support

**Severity:** HIGH

**Evidence:** [landing_screen.dart](C:/Users/Dell/bondly/lib/screens/landing_screen.dart)
mentions terms/privacy but provides no working destination. No support/help
workflow or policies were found.

**Expected behavior:** Store-accessible privacy policy, terms, community
guidelines and support/reporting destinations.

**Recommended action:** Publish legal documents and link them from the app.
Professional legal review is recommended.

### Live-room participant counters

**Severity:** MEDIUM

**Exact path:** `lib/services/firestore_service.dart`

**Evidence:** `joinRoom` and `leaveRoom` increment/decrement a Firestore field
without a transaction or non-negative guard.

**Expected behavior:** Participant count changes should remain consistent
under duplicate leave, reconnect and concurrent updates.

**Recommended action:** Use a transactional participant-membership subcollection
or transactional increments with a non-negative guard.

### Gift publication reconciliation

**Severity:** MEDIUM

**Exact paths:**

- `bondly_backend/apps/wallet/views.py`
- `bondly_backend/apps/wallet/services.py`
- `bondly_backend/apps/wallet/models.py`

**Evidence:** Gift ledger operations have `firestore_published=False`; retries
can retry publication. No scheduled reconciliation worker or Django admin
outbox view was found.

**Expected behavior:** Stuck publications should be enumerated and retried
automatically or reconciled by an operator.

**Recommended action:** Add a scheduled reconciliation task or an admin action
that retries un-published gift operations.

### Platform commission reporting

**Severity:** MEDIUM

**Exact paths:**

- `bondly_backend/apps/wallet/services.py`
- `bondly_backend/apps/wallet/constants.py`

**Evidence:** Platform commission is stored in operation metadata but there is
no separate platform wallet or reconciliation report.

**Expected behavior:** Finance staff should be able to reconcile gross revenue,
speaker earnings and platform commission.

**Recommended action:** Add an auditable reconciliation/report endpoint or
periodic ledger report.

### API rate limiting

**Severity:** MEDIUM

**Exact path:** `bondly_backend/bondly_backend/settings.py`

**Evidence:** No DRF throttle configuration was found.

**Expected behavior:** Authentication, gift, payment, withdrawal and webhook
routes should have appropriate abuse controls.

**Recommended action:** Configure scoped throttles and infrastructure-level
limits, especially for login-adjacent registration, payment verification and
gift APIs.

### Logging and monitoring

**Severity:** MEDIUM

**Exact paths:**

- `bondly_backend/bondly_backend/settings.py`
- `bondly_backend/gunicorn.conf.py`

**Evidence:** Console logging and basic Gunicorn access/error logs exist.
No external log aggregation, metrics, alerting or structured audit sink is
configured.

**Expected behavior:** Production financial failures and external-service
outages should be alerted and retained.

**Recommended action:** Configure centralized logs, metrics, uptime checks,
error tracing and alerts.

### Database backups

**Severity:** HIGH

**Evidence:** No backup, restore or PITR procedure is implemented in the
repository.

**Expected behavior:** PostgreSQL production data must have tested automated
backups and restore drills.

**Recommended action:** Configure provider backups/PITR and document restore
procedures. External infrastructure work is required.

## 5. Critical blockers

1. No production Django secret configuration was externally verified.
2. No PostgreSQL production database or migration approval was supplied.
3. Firebase Authentication and Firestore rules were not exercised against real
   credentials.
4. Firebase service-account configuration is not externally verified.
5. Razorpay Test credentials and real sandbox checkout are not available.
6. Agora credentials and signed callback delivery are not externally verified.
7. No two-device Agora call was performed.
8. Call billing remains disabled and must remain disabled.
9. Android release signing is not ready.
10. No Android physical device was connected during this audit.
11. Account deletion/report/block and public legal destinations are incomplete.

## 6. High-priority issues

- Replace or require the production API URL; HTTP placeholder and cleartext
  transport are not valid launch configurations.
- Configure release signing and a production package ID.
- Configure PostgreSQL, TLS, backups and migration approval.
- Configure and verify Firebase, Firestore, Razorpay and Agora externally.
- Provide payment, withdrawal, gift and callback reconciliation operations.
- Add account deletion, reporting/blocking and moderation workflows.
- Add privacy/terms/community/support destinations.
- Add DRF throttling and infrastructure abuse controls.

## 7. Medium- and low-priority issues

### Medium

- Firestore room participant counters need transactional consistency.
- Video UI placeholders and video call code remain in the repository. V1 audio
  should not silently depend on video permissions or behavior.
- The live-room screen has a comment and visual treatment describing a speaker
  video placeholder, but no video SDK startup for rooms. This is a product/UX
  concern, not an evidence of a live video call.
- Gift outbox records exist in ledger form but lack a scheduled reconciler.
- Platform commission lacks a finance report.
- Centralized monitoring is absent.
- `SECURE_HSTS_SECONDS` defaults to 300; a production launch should use a
  deliberate long HSTS policy after HTTPS is verified.

### Low

- The Android launcher label is lowercase `bondly`.
- Camera permission exists even though V1 is audio-only. It can remain for
  existing future video code but is unnecessary for V1.
- The repository includes staticfiles build artifacts and SQLite database
  backup artifacts. Deployments should exclude these from source/runtime.

## 8. Security findings

### Positive findings

- Django is the financial authority for balances and operations.
- Firebase UID and identity are derived from verified ID tokens.
- Firestore rules deny financial collections and protect wallet/role fields.
- Room creation is tied to the authenticated Firebase UID.
- Gift, withdrawal and payment operations use server-side catalog values.
- Client duration and token fields are excluded from call billing.
- Admin withdrawal and KYC actions record reviewer identity/timestamps.
- HTTPS/security settings are code-supported in production mode.

### Security risks

| Severity | Path | Evidence | Risk |
|---|---|---|---|
| HIGH | `bondly_backend/bondly_backend/settings.py` | No DRF throttling | Brute force and API abuse |
| HIGH | `android/app/build.gradle.kts` | Debug signing for release | App update/signature risk |
| HIGH | `lib/services/api_service.dart` | Placeholder base URL fallback | Misrouting or failed API connectivity |
| MEDIUM | `firestore.rules` | Participant field unrestricted beyond only participant updates | Room count inconsistency |
| MEDIUM | `bondly_backend/apps/calls/views.py` | No external callback device verification | Call evidence unconfirmed |
| MEDIUM | `bondly_backend/apps/payments/views.py` | Independent Gateway fetch absent credentials will fail closed | Payment integration unavailable until credentials |

## 9. Financial integrity findings

### Verified

- 70/30 split is centralized in
  `bondly_backend/apps/wallet/constants.py`.
- Integer floor rounding is deterministic:
  `speaker = gross * 70 // 100`, commission is the remainder.
- Gift debit and 70/30 earnings credit are atomic.
- Wallet operations and transactions use row locking and unique idempotency keys.
- `PositiveBigIntegerField` and database constraints prevent negative ledger
  balances.
- Withdrawal reservation and refund operations are idempotent.
- Payment totals use the server package catalog.
- Captured webhook credit and replay event recording are transactionally grouped.
- Duplicate payment IDs and event IDs are protected.
- Call billing is disabled in [settings.py](C:/Users/Dell/bondly/bondly_backend/bondly_backend/settings.py).

### Risk

- Platform commission is metadata-only and no platform balance/reconciliation
  report exists.
- Razorpay and call billing external behavior is only mocked or local-tested.
- Partial call charging would allow unpaid call time if billing were enabled;
  it must remain disabled until a live balance/termination policy is externally
  verified and approved.
- No real wallet/payment/withdrawal transaction was executed.

## 10. Agora readiness

**Status: NEEDS EXTERNAL VERIFICATION**

Verified in code:

- Server-generated RTC tokens with app ID/certificate.
- Caller/callee channel authorization.
- Signature validation.
- Replay notice IDs.
- Channel-destruction settlement and participant join timestamps.
- Client `/end/` cannot settle a billing-enabled connected call.
- Individual leave events do not settle the call.

External requirements:

- Agora App ID and App Certificate.
- Agora Customer Secret for callback signatures.
- Notification callback HTTPS route and dashboard configuration.
- Correct callback event delivery for join/leave/channel destruction.
- Two Android devices or an emulator plus physical device.
- Real microphone and RTC network testing.
- Independent call duration and settlement verification.
- Explicit approval before setting `CALL_BILLING_ENABLED=True`.

## 11. Firebase and API readiness

**Status: NEEDS EXTERNAL VERIFICATION**

Verified:

- Flutter obtains Firebase ID tokens and sends bearer authorization.
- One retry occurs after a 401 using forced token refresh.
- Django verifies ID tokens through Firebase Admin.
- Firestore rules protect role and financial fields.
- API timeout handling exists.

External requirements:

- Backend Firebase service account.
- Production Firebase project and authorized Android app IDs.
- Firestore rules deployment.
- Firebase Auth provider and account configuration.
- Network/DNS/API base URL verification.
- Real unauthorized/expired-token behavior.

## 12. Infrastructure and deployment readiness

**Status: BLOCKED BY EXTERNAL CONFIGURATION**

Available:

- PostgreSQL URL parser requiring TLS.
- SQLite local fallback.
- Gunicorn configuration.
- Nginx example.
- systemd example.
- WhiteNoise static settings.
- Health endpoint and database availability check.
- HTTPS redirects and secure cookie settings in production mode.

Missing or unverified:

- Real PostgreSQL database.
- Migration application approval and backup plan.
- Production secrets and domain.
- HTTPS certificate.
- Static/media storage policy.
- Log aggregation and alerts.
- Health probe/load balancer integration.
- Database backup/PITR and restore test.
- Secret manager or environment ownership.
- Production CORS/CSRF host values.
- Rate limiting and DDoS protection.
- Deployment process and rollback.
- Process restart/worker health verification.

## 13. Android release readiness

**Status: INTERNAL BUILD READY / RELEASE NOT READY**

Existing debug artifact:

- `build/app/outputs/flutter-apk/app-debug.apk`
- Package `com.example.bondly`
- Min SDK 24
- Target SDK 36
- Compile SDK 36
- Internet, RECORD_AUDIO and CAMERA permissions

No physical Android device was connected. The existing APK was inspected,
not rebuilt during this audit.

Release blockers:

- Debug signing for release.
- Template package ID.
- Keystore and Play signing setup.
- Production API URL.
- Real Firebase app registration.
- Privacy and account-deletion policy.
- Google Play Data Safety/declaration work.
- Razorpay/Agora external setup.

## 14. Legal and compliance considerations

The following require professional review and external implementation:

- Privacy policy and data-retention policy.
- Terms of service.
- Community guidelines.
- User reporting and blocking.
- Account deletion and data export.
- KYC identity and bank-information handling.
- Withdrawal and payout compliance.
- Indian tax, GST and financial reporting obligations.
- Razorpay merchant, refund and disclosure requirements.
- Google Play data safety and financial feature policies.
- Microphone/camera consent disclosure.
- Incident response and breach notification procedures.

No claim of legal or regulatory compliance can be made from this audit.

## 15. Automated test results

| Check | Result |
|---|---|
| `python manage.py test` | PASS — 143 passed, 1 skipped |
| `python manage.py check` | PASS |
| `python manage.py makemigrations --check --dry-run` | PASS — no changes detected |
| `flutter analyze` | PASS — no issues |
| `flutter test` | PASS — 32 tests passed |
| Android APK artifact inspection | PASS — package/permission metadata verified |
| Android debug rebuild | NOT RERUN THIS AUDIT — existing artifact inspected only |
| Physical Android device test | NOT RUN — no device/emulator detected |

No real Firebase, Razorpay, Agora, PostgreSQL or payment/withdrawal call was
executed.

## 16. Exact file paths for findings

- `bondly_backend/bondly_backend/settings.py`
- `bondly_backend/bondly_backend/urls.py`
- `bondly_backend/gunicorn.conf.py`
- `bondly_backend/nginx.conf.example`
- `bondly_backend/bondly.service.example`
- `bondly_backend/.env.example`
- `bondly_backend/README.md`
- `bondly_backend/apps/users/authentication.py`
- `bondly_backend/apps/users/views.py`
- `bondly_backend/apps/users/admin.py`
- `bondly_backend/apps/wallet/constants.py`
- `bondly_backend/apps/wallet/models.py`
- `bondly_backend/apps/wallet/services.py`
- `bondly_backend/apps/wallet/views.py`
- `bondly_backend/apps/payments/views.py`
- `bondly_backend/apps/payments/models.py`
- `bondly_backend/apps/payments/catalog.py`
- `bondly_backend/apps/withdrawals/admin.py`
- `bondly_backend/apps/withdrawals/models.py`
- `bondly_backend/apps/withdrawals/views.py`
- `bondly_backend/apps/calls/views.py`
- `bondly_backend/apps/calls/models.py`
- `bondly_backend/apps/calls/agora_token.py`
- `bondly_backend/apps/rooms/views.py`
- `bondly_backend/apps/kyc/admin.py`
- `firestore.rules`
- `lib/services/api_service.dart`
- `lib/services/firestore_service.dart`
- `lib/main.dart`
- `lib/firebase_options.dart`
- `lib/screens/landing_screen.dart`
- `lib/screens/listener/live_room_screen.dart`
- `lib/screens/listener/listener_profile_screen.dart`
- `lib/screens/speaker/speaker_profile_screen.dart`
- `lib/screens/speaker/go_live_screen.dart`
- `lib/screens/speaker/speaker_kyc_screen.dart`
- `lib/screens/speaker/speaker_earnings_screen.dart`
- `lib/screens/payment_page.dart`
- `lib/screens/call_screen.dart`
- `android/app/build.gradle.kts`
- `android/app/src/main/AndroidManifest.xml`
- `android/app/google-services.json`
- `android/local.properties`
- `pubspec.yaml`

## 17. Recommended fixes in priority order

1. Configure a real HTTPS API URL and reject placeholder builds.
2. Configure Firebase and Firestore credentials/rules against the real project.
3. Configure PostgreSQL, backups and approved migrations.
4. Complete and verify Razorpay sandbox capture, webhook and replay handling.
5. Configure Agora callbacks and perform real two-device calls.
6. Keep call billing disabled until all Agora/economic approval is complete.
7. Configure release signing and production package ID.
8. Implement account deletion and reporting/blocking.
9. Publish and link privacy, terms, community guidelines and support pages.
10. Add transaction reconciliation/reports and an asynchronous gift outbox
    reconciler.
11. Add rate limiting and centralized monitoring.
12. Replace Firestore participant counters with membership-based transactions.

## 18. External actions requiring involvement

- Provide a production PostgreSQL database and approved migration plan.
- Provide Firebase credentials and deploy approved Firestore rules.
- Provide Razorpay Test API keys and configure sandbox webhooks.
- Provide Agora App ID, certificate and notification secret.
- Configure Agora notification callbacks.
- Supply and verify HTTPS domain/DNS/certificate.
- Provide and protect a release keystore.
- Choose and register a final Android application ID.
- Perform real sandbox, Firebase and physical two-device tests.
- Supply backup and monitoring infrastructure.
- Obtain final legal/compliance review.

## 19. Final production-readiness verdict

**INTERNAL TEST READY**

The application has a credible implementation and passes the local Django and
Flutter suites. It is ready for controlled integration testing in a prepared
development environment. It is not ready for production launch or public beta
until external integrations, release signing, legal workflows, physical-device
testing and operations are complete.
