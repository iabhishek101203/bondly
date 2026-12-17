# Bondly Project Progress Report

- **Audit date:** 2026-12-16
- **Repository:** `iabhishek101203/bondly`
- **Branch / commit:** `checkpoint/bondly-django-flutter` / `95b5bea4869837937d4589f1ce8cb68fade4cbd7`
- **Initial worktree:** clean; no application files were changed during this audit.

## Scope and evidence

The checkout contains a Flutter app (`lib/`, `android/`, `ios/`, `web/`, `windows/`, `macos/`, `linux/`), a Django backend (`bondly_backend/`) with `users`, `rooms`, `calls`, `kyc`, `payments`, and `withdrawals` apps, and one Flutter widget test. Firebase Auth and Firestore are used directly by Flutter; `firebase_options.dart` and Android client configuration are present, while Django also verifies Firebase ID tokens. Agora RTC and Razorpay server packages are declared in the backend. The Flutter Agora engine is present, but `razorpay_flutter` is not.

The requested `AUDIT_REPORT.md`, `ARCHITECTURE.md`, `IMPLEMENTATION_LOG.md`, `TEST_REPORT.md`, `SECURITY_AUDIT.md`, `DEPLOYMENT_GUIDE.md`, and `PRODUCTION_CHECKLIST.md` do not exist in this checkout. The root README is the standard Flutter starter text. `bondly_backend/README.md` documents the intended architecture, but several documented flows are not connected in the current code.

The findings below distinguish code and local unit-test evidence from behavior that could not be verified against live Firebase, Razorpay, Agora, or a deployed backend. No production credentials, real payments, or production data were used.

## A. Overall progress

**Assessment: functional UI prototype with a partially built Django API; not a reliably integrated or release-ready application.**

There is a substantial Flutter UI, Firebase-backed account/profile and discovery code, persistent Firestore chat, and Django endpoint/model/test scaffolding. However, the key real-time and financial flows either bypass Django or are not connected to their backend implementations. The payment checkout is explicitly simulated, calls use a placeholder Agora app ID and empty token, and the live-room background is a static placeholder. The existing automated tests do not establish end-to-end behavior.

No percentage is assigned: the visible UI and backend scaffolding are not a meaningful measure of working features, and no live-service integration tests were possible.

## B. Feature-wise status

| Feature | Frontend | Backend | Integration | Testing | Overall Status |
|---|---|---|---|---|---|
| Registration and login | Firebase email/password forms; friendly error messages | Firebase bearer authentication and user auto-creation | Registration writes only to Firestore; backend user defaults to listener until separately updated | Firebase auth is mocked in Django tests; no Flutter flow test | **Partially implemented** |
| Role and profile | Listener/speaker role selection; Firestore profile editing | Profile API supports updates, including role | UI does not call profile API; role is not synchronized | Django tests explicitly permit role change | **Inconsistent; security risk** |
| Speaker discovery | Live-room and online-speaker Firestore streams; category and gender/preference filters | Room list endpoints exist | Screens read Firestore, not Django endpoints; no text search | Not tested against Firestore | **Partially implemented** |
| Room/live sessions | Create room metadata in Firestore; listener sees room cards | Django room audit endpoints | Not connected; no Agora stream; the `endRoom` helper has no UI call site | API unit tests pass; no live media test | **Room records work in code; live media/end flow are UI-only/incomplete** |
| One-to-one audio/video calls | Agora screen, controls, timer, call-history UI | Agora token and call-session endpoints | Screen bypasses API, uses fixed channel and empty token; backend-issued channel/token unused | Two Django Agora tests fail; no device call test | **Broken** |
| Chat | Firestore messages, streams, per-pair conversation IDs, seen/delete UI | No chat API | Direct Firestore integration | Not tested against a Firebase project or security rules | **Implemented in code; runtime/security unverified** |
| Wallet and rewards | Firestore token balance; client-side gift, reward and withdrawal methods | Daily reward log; payment and withdrawal records | Reward API does not credit tokens; most wallet actions bypass API | Backend reward tests pass; no wallet integration tests | **Unsafe and split across stores** |
| Gifts and speaker earnings | Gift UI and earnings display | No authoritative gift ledger endpoint | Flutter batch directly changes listener tokens, speaker earnings, and commission records | Not tested against Firestore | **Implemented client-side; not financially trustworthy** |
| Payments | Package chooser and order screen | Razorpay order, verification, webhook, and history endpoints | Order creation is called; checkout SDK is commented out; verification callback is unreachable | Mocked API tests; no real checkout or webhook test | **Not functional end-to-end** |
| KYC | Form and status UI | KYC request model, API, Django admin review | Flutter writes separately to Firestore; backend submission/status API unused; admin does not update Firestore | Backend KYC tests pass; no document/storage test | **Partially implemented and data flow is inconsistent** |
| Withdrawals | Balance display, request form, Firestore history | Authenticated request/history API and admin actions | Flutter never calls the API; backend does not verify or reserve the balance | API tests pass for request recording/gates, not balance safety | **Unsafe; no consistent source of truth** |
| Dashboard, navigation, profile | Listener/speaker routing, tabs, profile and earnings screens | Profile endpoints exist | Mainly Firestore-fed; some displayed stats are not server-verified | Only the unrelated counter smoke test exists | **UI prototype; partial data integration** |

### Frontend-to-backend integration trace

| User action / screen | Flutter service / API call | Django endpoint and business logic | Data operation and Flutter response |
|---|---|---|---|
| Register/sign in (`UserRegistrationScreen`, `SignInScreen`) | Firebase Auth; `FirestoreService.createOrUpdateUser` on registration | No registration endpoint. First authenticated API request runs `FirebaseAuthentication` and auto-creates a Django `BondlyUser` with default listener role. | Firebase Auth identity plus `users/{uid}` Firestore document; UI routes to interests/home. Role is not synchronized to the Django record. |
| Edit profile (`ProfileScreen`) | `FirestoreService.updateProfile`; no `ApiService.updateMe` call | `PUT /api/users/me/` → `users.views.me` and `UserUpdateSerializer` exist, but are unused by this screen. | Firestore user document is updated; UI does not show a saved/error result reliably. |
| Discover speakers/rooms (`ListenerHome`, `ListenerConnectScreen`) | `getLiveRooms`, `getOnlineSpeakers` Firestore streams | `GET /api/rooms/` exists but is not called by these screens. | Firestore `rooms`/`users` snapshots update cards and speaker rows; search is limited to category/preference filters. |
| Send chat (`ChatScreen`, room chat) | `ChatService.sendMessage` and `getMessages` | No Django chat endpoint. | Writes `chats/{pair}/messages` and chat summary documents; Firestore snapshots render messages. Rules and runtime behavior are unverified. |
| Send gift (`GiftPanel`) | `FirestoreService.sendGift`; no API call | No authoritative gift endpoint. | Client batch decrements listener `tokens`, increments speaker `earningTokens`, and writes gift/commission documents; snackbar follows batch success. |
| Start/end live (`GoLiveScreen`, `SpeakerDashboard`) | Start calls `FirestoreService.createRoom`; no room API call. The `endRoom` helper has no UI call site; dashboard currently tells a live speaker “already live.” | `POST /api/rooms/`, `POST /api/rooms/{id}/end/`, and sync endpoint exist but are unused by Flutter. | Firestore room/user documents are written on start; no connected end action or media stream. |
| Place audio/video call (`CallScreen`) | Direct Agora SDK call; `VerificationService.getAgoraToken` and `ApiService.getAgoraToken` are unused. | `POST /api/calls/agora-token/` creates a `CallSession`; `POST /api/calls/{id}/end/` records client-supplied duration/tokens. | Current UI instead joins a locally derived channel with empty token and placeholder app ID; it only writes a local-user Firestore call-history record on end. |
| Claim daily reward | `FirestoreService.claimDailyReward` exists but no screen calls it; `ApiService.claimDailyReward` is also unused. | `POST /api/users/rewards/daily/claim/` → unique `DailyRewardLog`; logic returns reward/streak. | Backend does not credit Firestore. Separate client transaction changes Firestore directly if invoked; no integrated response/balance flow. |
| Buy tokens (`PaymentPage`) | `ApiService.createPaymentOrder` is called; SDK success and `verifyPayment` callback are dead/commented. | `POST /api/payments/create-order/` creates a Razorpay order and `Payment` row; verify/webhook handlers can mark completion and credit Firestore. | Current Flutter waits two seconds and shows a pending order dialog. No checkout or authoritative paid response occurs. |
| Submit KYC (`SpeakerKycScreen`) | Direct Firestore writes; `VerificationService.submitKyc/getKycStatus` are unused. | `POST /api/kyc/submit/` mirrors a request; Django admin approves/rejects and updates Django user status only. | Flutter writes full bank account plus pending status to Firestore and displays success; admin status is not synchronized back to that document. |
| Request withdrawal (`SpeakerDashboard`) | `FirestoreService.requestWithdrawal`; `ApiService.requestWithdrawal` is unused. | `POST /api/withdrawals/request/` checks Django role/KYC and records a row, but does not check/reserve the wallet balance. | Flutter writes Firestore request then separately decrements balance; earnings screen reads Firestore history, not Django status. |

## C. Working features verified

These are verified as local code paths or isolated backend tests—not as live Firebase/Razorpay/Agora behavior:

- `flutter analyze` completed with **no issues**.
- Flutter package resolution completed offline.
- Django `manage.py check` completed with no issues.
- Of 44 Django tests, 42 passed. Passing coverage includes local API/database paths for room operations, KYC records, payment order creation with a mocked Razorpay client, payment signature verification with Firestore credit mocked, daily-reward deduplication, and withdrawal record creation/KYC-role checks.
- Chat, Firestore profile, room, and gift code uses Firestore streams/writes, but these paths were not verified against deployed Firebase configuration or security rules.

## D. Partially working features

- **Authentication/profile:** Firebase registration, login, sign-out, and persistent Firebase session routing are present. New Firebase identities are created as Django listener records on first API use. The chosen role is only written to Firestore, while the Django role remains its default unless a separate API update is made.
- **Discovery:** Firestore streams make online speakers and live-room records observable in real time. Filtering is limited to category and gender/preference; there is no text-search flow. Online status is set on app entry/sign-out, but write errors are swallowed and there is no presence heartbeat to recover stale status after a crash.
- **Chat:** Messages are persisted and streamed from Firestore. Error states are not surfaced consistently, and access controls cannot be audited because Firestore rules are absent from this repository.
- **Rooms:** Creating a room changes Firestore records and can populate the feed. There is no connected end-room action, and a room is not an actual live audio/video stream; its screen renders a static speaker avatar/background.
- **Daily rewards:** A Django endpoint creates a unique daily log and calculates a streak. It does not update Firestore balance, and the Flutter UI does not call it. A separate client-side Firestore transaction exists but is not connected to the backend claim flow.
- **KYC:** Django stores masked fields and offers admin review, but the Flutter form writes a different document/schema directly to Firestore. Approval in Django is not synchronized back to Firestore, which is what the app UI reads.
- **Payments:** Django can create an order and has signature/webhook handlers. Flutter only calls order creation, waits two seconds, then displays “Order Created”; it does not launch a payment SDK or mark a payment successful.

## E. Broken features and root causes

| Feature / impact | Root cause | Affected files/modules | Suggested fix |
|---|---|---|---|
| Razorpay purchase cannot complete | `razorpay_flutter` is absent; SDK callbacks are commented out; `_onPay` ends in a temporary delay and pending-order dialog. | `lib/screens/payment_page.dart`, `pubspec.yaml` | Integrate checkout and cancellation/error callbacks; only show success after authoritative verified credit. |
| Audio/video calls cannot join the intended session | Flutter uses `YOUR_AGORA_APP_ID`, joins with `token: ''`, and derives its own channel. It never requests Django's token or ends the Django session. | `lib/screens/call_screen.dart`, `lib/services/verification_service.dart`, `bondly_backend/apps/calls/views.py` | Obtain server-issued channel/token for both participants, configure the real app ID safely, and persist call termination server-side. |
| “Go live” is not a live stream | Room creation only writes Firestore metadata; no Agora publisher or remote viewer exists in the live-room screen. | `lib/screens/speaker/go_live_screen.dart`, `lib/screens/listener/live_room_screen.dart`, `lib/services/firestore_service.dart` | Implement and test a real publish/join flow, or label room cards as non-live until then. |
| Speaker role and backend profile disagree | Registration writes role to Firestore only; backend auth creates a listener by default. The profile API is not called by Flutter. | `lib/screens/user_registration_screen.dart`, `lib/services/firestore_service.dart`, `bondly_backend/apps/users/authentication.py` | Synchronize profile/role through a trusted API and enforce role-change policy server-side. |
| KYC submission/status diverges between app and admin | Flutter writes full `bankAccount` to a Firestore document and returns success without calling `VerificationService.submitKyc`; admin updates Django only. | `lib/screens/speaker/speaker_kyc_screen.dart`, `lib/services/verification_service.dart`, `bondly_backend/apps/kyc/` | Submit through an authenticated backend, securely handle documents, and propagate authoritative review status to the client. |
| Withdrawals are not reserved safely or reflected in backend | UI checks then writes Firestore withdrawal and deducts balance in separate operations. It does not call Django. Django only records a request and does not check/reserve balance. | `lib/services/firestore_service.dart`, `lib/screens/speaker/speaker_dashboard.dart`, `bondly_backend/apps/withdrawals/views.py` | Make the backend atomically validate and reserve funds with idempotency; define refund and status-sync behavior. |
| Django daily reward API does not award wallet tokens | It persists only `DailyRewardLog`; the Flutter API client is unused and the independent Firestore reward implementation bypasses it. | `bondly_backend/apps/users/views.py`, `lib/services/api_service.dart`, `lib/services/firestore_service.dart` | Use one authoritative claim operation that atomically records the claim and credits the wallet. |
| Django app schema is not represented by migrations | No migrations directories/files are present for the six Django apps. A “no changes detected” result is not proof that a fresh deployment creates their tables. | `bondly_backend/apps/*/`, `bondly_backend/deploy.sh` | Generate and commit initial migrations; validate deploy on an empty database. |
| Android build is blocked in this environment | Gradle stops while configuring Agora because the local Android NDK lacks `source.properties`. | Android SDK/NDK installation; `android/app/build.gradle.kts` | Repair/reinstall the local NDK, then rerun the build; the audit did not delete or replace local SDK files. |

## F. Missing features

- Production-ready Razorpay checkout and tested payment success, cancellation, failure, refund, and webhook lifecycle.
- Server-authoritative wallet/earnings ledger and a unified transaction history.
- Real Agora call and live-room end-to-end participant flows, reconnection, and server-derived duration/earnings.
- Server-authoritative reward crediting and reliable duplicate prevention across Firestore/Django.
- Secure KYC document upload/storage, actual identity verification, and consistent approval/rejection synchronization. Persona settings exist, but no Persona integration is present.
- Withdrawal balance reservation, idempotency key, failure refund, and synchronized status history.
- Firestore security rules and Firebase deployment configuration in the repository; the deployed rules cannot be inferred from local code.
- Automated Flutter tests for real Bondly screens and service behavior; end-to-end tests across Firebase, Django, Agora, and Razorpay.
- A production deployment guide/checklist and the requested audit/architecture/test reports.
- Complete search/conversation discovery and notification/push implementation.

## G. Security issues

Severity reflects code risk; Firebase deployment settings and backend deployment credentials were unavailable, so deployed exposure is not asserted where noted.

### Critical

1. **Unsigned webhook accepted when its secret is unset.** `razorpay_webhook` verifies the HMAC only inside `if webhook_secret`; with an empty value it processes a public `payment.captured` request without signature validation. The checked-in settings default the secret to empty and the local `.env` is absent. Require a configured secret and reject requests if it is missing; also verify the order/user/amount/currency against the stored order before credit.
2. **Financial balances are client-writable in the Flutter architecture.** Gift sending directly decrements listener tokens and increments speaker earnings in a client Firestore batch; token helpers and withdrawals also mutate Firestore from Flutter. No Firestore rules are checked in, so these write permissions cannot be validated. Deny clients direct writes to balances/ledger records and move financial mutations to an authenticated, transactional backend.
3. **Withdrawal request is not a server-side balance hold.** The client performs a non-atomic balance check, creates a request, then separately decrements balance. Django’s request endpoint trusts the submitted token amount and creates only an audit row; it performs no balance check/reservation. Concurrent requests, retries, or partial write failure can cause over-withdrawal, lost balance, or unbacked payout requests. Implement server-side atomic reservation, idempotency, and failure refunds before allowing real withdrawals.

### High

1. **Payment amount/token quantities are client-controlled.** `CreateOrderSerializer` accepts any positive token count and amount; there is no server-side package catalog or price lookup. The server then creates the Razorpay order and later credits those submitted token quantities. Enforce package ID, price, tokens, and bonus values from a server-owned catalog.
2. **Payment credit is vulnerable to duplicate/racing processing.** Webhook and client verification both increment Firestore before persisting `tokens_credited`; there is no transaction/lock or durable idempotency record around the external credit. Concurrent webhook/verification requests can both see an uncredited row. A unique payment ID column is not enforced as unique. Use one authoritative credit path and idempotent ledger/outbox semantics.
3. **Authenticated users can change their own backend role.** `UserUpdateSerializer` exposes `role`; `PUT /api/users/me/` accepts it, and an existing test explicitly confirms a listener can set `speaker`. Apply server-side role policy and never trust the client to grant a privileged role.
4. **Unsafe production defaults and HTTP client default.** Django defaults to `DEBUG=True` and `django-insecure-change-me-in-production`; debug mode allows all CORS origins. `check --deploy` reports six security warnings, including DEBUG, weak/default secret, missing HSTS/SSL redirect, and non-secure cookies. Flutter’s API default is `http://YOUR_EC2_ELASTIC_IP:8000`, which would send Firebase bearer tokens over cleartext if used. Fail closed on production configuration and require HTTPS.
5. **Sensitive KYC data stored directly by the client.** The Flutter KYC form writes the full bank account number to Firestore, while Django stores only last four digits. Rules and deployed access controls are unavailable for review. Minimize/avoid plaintext storage, route through a protected backend, and audit retention/access.

### Medium

1. **Private profile fields exposed through “public” profile API.** Any authenticated user can request another user’s profile; `BondlyUserSerializer` includes email and phone. Return only fields intended for public display.
2. **No API throttling configured.** REST framework settings define no throttles; add limits for authentication-adjacent, payment, KYC, and withdrawal endpoints.
3. **Android permission declarations are misplaced.** Main manifest places `CAMERA` and `INTERNET` declarations inside the activity, and there is no `RECORD_AUDIO` declaration despite runtime microphone requests. The debug/profile manifests separately add Internet, but release permission behavior was not verified because the build stopped at NDK setup. Correct manifest placement and validate release APK permissions.

## H. Build and test results

| Command | Result |
|---|---|
| `flutter pub get --offline` | **PASS** — dependency resolution completed; one package has a newer incompatible version available. |
| `flutter analyze` | **PASS** — “No issues found.” |
| `flutter test` | **FAIL** — sole `Counter increments smoke test` expects counter widgets that do not exist in Bondly. Launching the actual app also throws `[core/no-app]` because the test does not initialize Firebase. |
| `python manage.py check` | **PASS** — no issues. |
| `python manage.py test` | **FAIL: 42/44 passed.** Two Agora token tests return 503 and do not create a session because their patch targets `apps.calls.agora_token.build_rtc_token`, while the view uses the imported function from `apps.calls.views`; the real builder runs without configured Agora credentials. |
| `python manage.py makemigrations --check --dry-run` | **PASS output:** “No changes detected.” **Caveat:** the six apps have no migrations directories/files in this checkout; this output does not establish that a fresh production database will receive the schema. |
| `python manage.py check --deploy` | **WARNINGS:** six Django security warnings: no HSTS, SSL redirect disabled, default/weak secret, insecure session cookie, insecure CSRF cookie, and `DEBUG=True`. |
| `flutter build apk --debug` | **FAIL / environment-blocked:** Gradle reports `NDK ...\ndk\27.0.12077973 did not have a source.properties file`; build failed during Agora plugin configuration after 5m 2s. |
| `python -m pip install -r requirements.txt` | **FAIL / environment-blocked:** pinned `psycopg2-binary==2.9.9` attempted a source build on Python 3.13 and requires unavailable Microsoft Visual C++ 14+. The remaining declared backend dependencies were installed without that package so SQLite checks/tests could run. |

**Not tested:** real Firebase Auth/Firestore access, deployed Firestore rules, a physical/emulated call, actual Razorpay checkout/webhook, production database/PostgreSQL migrations, and live API integration. `bondly_backend/.env` and Firebase Admin credentials are absent. No real payment credentials or production financial data were used.

## I. Deployment readiness

| Target | Assessment | Evidence |
|---|---|---|
| Local development | **Partial / needs setup** | Flutter dependencies and static analysis pass. Flutter widget test fails; default Django API URL is a placeholder; backend `.env`/Firebase Admin credentials are absent. Android build is blocked by local NDK. |
| Internal testing | **Not ready for feature validation** | UI can be explored after Firebase setup, but calls/payments are not connected and wallet/KYC/withdrawal changes are not safe to test against valuable data. |
| Closed beta | **Not ready** | No authoritative wallet/withdrawal controls, no secure verified payment lifecycle, role escalation via profile API, no audited Firestore rules, and insufficient integration tests. |
| Production release | **No-go** | Critical financial/webhook risks, unsafe settings defaults, no app migrations, broken Agora join flow, incomplete Razorpay flow, and no successful Android build. Django `check --deploy` reports six warnings. |

## J. Prioritized action plan

| # | Task | Reason | Files/modules affected | Dependencies | Acceptance criteria |
|---:|---|---|---|---|---|
| 1 | Make financial balances server-authoritative | Prevent client-side token/earnings manipulation and reconcile balances consistently. | `lib/services/firestore_service.dart`; Django payments/gifts/wallet services; Firestore rules/config | None | Clients cannot write token, earnings, commission, or financial ledger fields directly; backend uses atomic/idempotent transactions; rules are committed and tested. |
| 2 | Harden payment order and webhook processing | Prevent arbitrary token/price orders and unauthenticated or duplicate credits. | `bondly_backend/apps/payments/serializers.py`, `views.py`, `models.py`; payment tests | #1 | Server derives price/tokens from fixed package IDs; missing webhook secret fails closed; signature/order/user/amount/currency are matched; concurrent duplicate delivery credits once. |
| 3 | Rebuild withdrawals around atomic server reservation | Avoid overdraw, partial writes, missing refunds, and unbacked payout requests. | `bondly_backend/apps/withdrawals/`; `lib/screens/speaker/speaker_dashboard.dart`; `lib/services/firestore_service.dart` | #1 | Backend verifies available balance and KYC, reserves once by idempotency key, and restores the reserve exactly once on failure; app reads server status. |
| 4 | Enforce role authorization and synchronize account profiles | Stop self-promotion and remove Firestore/Django role disagreement. | `bondly_backend/apps/users/serializers.py`, `views.py`; registration/profile Flutter services | None | Role changes follow an explicit trusted policy; new speaker role is consistent across stores; tests reject unauthorized role changes. |
| 5 | Complete secure KYC submission and review sync | Current UI stores full bank account in Firestore and does not reach Django review. | `lib/screens/speaker/speaker_kyc_screen.dart`; `bondly_backend/apps/kyc/`; Firebase Storage/rules | #4 | Documents use protected storage; backend validates minimum fields and owns status; approval/rejection reaches the app; sensitive values are masked/encrypted and access-tested. |
| 6 | Integrate Razorpay checkout and payment result UX | Current user flow creates an order but cannot pay. | `pubspec.yaml`; `lib/screens/payment_page.dart`; payment API | #2 | Test checkout success, cancellation, failure, delayed webhook, duplicate webhook, and support/reconciliation path using test credentials only; never show success before confirmed credit. |
| 7 | Connect Agora backend sessions to calls and live rooms | Existing call UI bypasses token service; live rooms are static. | `lib/screens/call_screen.dart`, `lib/screens/speaker/go_live_screen.dart`, `lib/screens/listener/live_room_screen.dart`; `bondly_backend/apps/calls/` | #4, backend config | Both call participants join the same server-created channel with valid scoped tokens; permissions, disconnect/reconnect, duration, termination, and live-room publish/view are tested on devices. |
| 8 | Unify daily rewards and transaction history | Avoid parallel client/server reward logic and make wallet changes auditable. | `bondly_backend/apps/users/views.py`; `lib/services/api_service.dart`, `firestore_service.dart`; wallet/history UI | #1 | One idempotent server claim both logs and credits; app displays authoritative balance and payment/gift/reward/withdrawal history. |
| 9 | Make backend schema and deployment reproducible | Fresh databases currently have no app migration files; deployment settings are unsafe by default. | `bondly_backend/apps/*/migrations/`; settings, deploy scripts, environment docs; Android manifests; `lib/services/api_service.dart` | #2–#8 as applicable | Initial migrations create all tables on an empty PostgreSQL database; production config fails closed; HTTPS enforced; deploy check passes; release manifest contains needed permissions. |
| 10 | Replace placeholder tests with feature and security coverage | Current Flutter test is unrelated and Django tests do not cross service boundaries. | `test/`; backend app tests; CI configuration | #1–#9 | Focused Flutter/widget and Django integration tests cover role, wallet, payments, KYC, withdrawals, and errors; mocked external services are explicit; CI runs analysis, tests, migration checks, and Android build successfully. |

