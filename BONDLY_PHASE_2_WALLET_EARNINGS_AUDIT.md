# BONDLY — Phase 2: Complete Wallet & Earnings Audit

- Audit date: 2026-12-16 (session `sess_390303bd-2ef1-4014-b242-4236e0d6e5d6`)
- Mode: READ-ONLY. No source files, UI, database records, migrations, packages, commits, pushes, or deployments were touched. The only file created is this report.
- Method: full static trace of the Flutter financial UI/service layer and the Django `wallet`, `payments`, `withdrawals`, `users`, `kyc`, `calls`, `rooms` apps, plus `firestore.rules` and its rules unit tests, followed by execution of the Django suites that had never been run in this workspace and the current Flutter suites. "Verified" below means verified by code reading or by an executed test run named in §10; nothing was exercised against live Firebase, Razorpay, Agora, or a deployed server.
- Note on `BONDLY_PROGRESS_REPORT.md` (untracked, pre-existing): several of its Critical/High claims (unsigned webhook when secret unset, client-controlled payment amounts, client-side Firestore gift/reward/withdrawal mutations, KYC bank numbers written to Firestore by the app, unrestricted self-role change) were re-checked against the current working tree during this audit and are already remediated there; they are not re-reported as current findings. That file is treated as untrusted historical context, not as evidence.

---

## 1. Overall wallet system health

**Assessment: financially sound core, with operational and integration debt around it.**

What is genuinely solid (code-verified and, where noted, test-verified):

- Single ledger. Every balance-changing operation goes through `apps/wallet/services.py::WalletService` and lands in `wallets` + `wallet_operations` + `wallet_transactions` with balance-after snapshots and DB check constraints for non-negative balances (`apps/wallet/models.py`).
- Concurrency. Wallet rows are locked with `select_for_update` in deterministic `pk` order (`_lock_wallets`, `apps/wallet/services.py:60-77`), so multi-party operations (gift sender/speaker) cannot deadlock or race. An overspend race test exists and passes on DBs with row locks (see the SQLite caveat in §10).
- Idempotency. Every mutation has a durable key: gifts `gift:<sender>:<key>` (`services.py:206-249`), payments `payment:<payment.pk>` (credit path, `services.py` `credit_payment`), withdrawals `withdrawal:<user>:<key>` plus a `(user, idempotency_key)` unique constraint (`apps/withdrawals/models.py`), daily rewards `daily-reward:<user>:<date>` plus a `(user, reward_date)` unique log. Duplicate calls return the existing operation; executed tests assert single credit for gifts (`apps/wallet/tests.py::test_gift_debits_listener_and_credits_speaker_once`), payments (`test_payment_credit_is_idempotent`), rewards (`test_daily_reward_duplicate_only_credits_once`, `apps/users/tests.py::test_duplicate_claim_does_not_double_credit`), and withdrawals (`test_withdrawal_reserves_funds_and_is_idempotent`).
- Refund/reversal. Withdrawal failure refunds `earning_balance` exactly once via a `WITHDRAWAL_REFUND` ledger row (`WalletService.fail_withdrawal`, tested in `apps/wallet/tests.py::test_failed_withdrawal_refunds_exactly_once`); completion records `withdrawn_delta` exactly once. Gift/payment operations are terminal by design; there is no refund path for payments (out of scope today).
- Auth. Every financial endpoint is Firebase-token authenticated (`apps/users/authentication.py` verifies `verify_id_token`; uid is never taken from the client). An unauthenticated financial mutation test returns 401/403 (`apps/wallet/tests.py::test_unauthenticated_financial_mutation_is_rejected`).
- Client-side authority. Flutter performs zero balance mutations. `lib/services/firestore_service.dart` writes only presence/room/favorites/call-statistics fields; `lib/screens/listener/gift_panel.dart` and the wallet/earnings screens only read `GET /api/wallet/` and post idempotent requests. Firestore rules block client writes to every financial user field, room financial fields, gift subdocuments, and `kyc_requests` (`firestore.rules:23-72, 119-125`), and the rules unit tests assert those denials (`firestore-tests/firestore.rules.test.js:36-43`).

What keeps this from being "healthy end-to-end": token purchases cannot complete (Razorpay SDK stub), call billing has no wallet operation at all, wallet activation for new users hinges on one env var, none of the seven Django apps has migrations, and four pre-existing backend tests are red (§10).

## 2. Overall speaker earnings system health

**Assessment: consistent within the Django ledger; integration and reconciliation gaps around it.**

- Displayed figures come from the ledger: `SpeakerDashboard._loadWallet` and `SpeakerEarningsScreen` render `earning_balance`, `total_withdrawn_tokens` and the transaction list from `GET /api/wallet/` and `GET /api/wallet/transactions/` (`lib/screens/speaker/speaker_dashboard.dart:48-58`, `lib/screens/speaker/speaker_earnings_screen.dart:37-40`). Gift crediting writes the same `earning_balance` (`apps/wallet/services.py:249`), so dashboard totals, "Available Balance", and history deltas agree by construction. There is no separate "pending earnings" store: reserved withdrawals reduce `earning_balance` at reservation time and reappear in history as `withdrawal_reserve`; in-flight payouts are visible only as `pending`/`processing` rows in withdrawal history. That is consistent, but the UI exposes no "pending payout" aggregate (see §4-I4).
- Withdrawable balance is exactly `earning_balance` gated by KYC approval and wallet status; the KYC gate was moved to the backend status endpoint in Phase 1B and is fail-closed (`speaker_dashboard.dart` `_onWithdrawTap`; `lib/models/kyc_status.dart::canRequestWithdrawal`).
- Reconciliation gaps: room audit rows (`apps/rooms/models.py`: `total_gifts_tokens`, `speaker_earned_tokens`) are never populated because Flutter never calls `POST /api/rooms/` / `/<id>/end/` (`lib/screens/speaker/go_live_screen.dart:44-49` writes Firestore only), and call earnings (`apps/calls/models.py`: `tokens_earned`) are never produced by any wallet operation. Both models exist precisely to cross-check the wallet ledger, so speaker earnings currently cannot be reconciled against room/call activity — a control gap, not a balance error.

## 3. Listener wallet issues

- **I1 (High, operational): default API base URL is a placeholder.** `lib/services/api_service.dart:21` defaults `BONDLY_API_URL` to `http://YOUR_EC2_ELASTIC_IP:8000`. Why: `String.fromEnvironment` falls back when the dart-define is missing. Expected: builds fail loudly or default to an HTTPS host baked per flavor. Files: `lib/services/api_service.dart`, build scripts/flavors. Test: a unit test asserting the resolved base URL is non-placeholder and HTTPS in release flavor; a debugPrint warning when the placeholder is detected at first request.
- **I2 (Medium, robustness): response parser can crash or swallow messages.** `api_service.dart:130` casts every decoded body to `Map<String, dynamic>`; a JSON array or an HTML error page that happens to parse crashes with an unhandled `TypeError`. Additionally Django/DRF errors carry `detail`, not `message`, so real 4xx/5xx bodies degrade to generic "Request failed." strings. Files: `lib/services/api_service.dart` (`_handleResponse`). Test: Dart unit tests feeding list bodies, HTML bodies, and `{"detail": "..."}` bodies, asserting typed `ApiException`s with the surfaced message.
- **I3 (Low, UX): wallet chip shows a bare `0` while the first wallet fetch resolves** and "Unavailable"/"Pending review" lack a retry affordance on `ListenerProfileScreen` (tap retries only when `snapshot.hasError`). Files: `lib/screens/listener/listener_home.dart` (`_buildWalletChip`), `lib/screens/listener/listener_profile_screen.dart`. Test: widget test with an injected failing future asserting a retry control appears.
- **I4 (Low, dead code): the unrouted legacy `ProfileScreen` still reads Firestore financial fields.** `lib/screens/profile_screen.dart:39` and `:482` use `currentUser?.tokens`, which nothing initializes anymore; the screen is not reachable from any route (grep for `ProfileScreen(` finds no call sites outside its own definition). Files: `lib/screens/profile_screen.dart`, `lib/models/user_model.dart:14-18,59` (`tokens`, `earningTokens`, `totalWithdrawn`, `streak`, `earningsInr` remain parsed). Expected: deletion of the dead screen and the dead model fields so no future screen reintroduces Firestore-sourced balances. Test: `flutter analyze` plus a grep-based guard or a compile-time pin that `UserModel` exposes no token/earnings fields.
- No instance of stale Firestore data overriding backend wallet data was found in any routed screen: every balance, earnings, streak and KYC figure now originates from a Django endpoint.

## 4. Speaker earnings issues

- **I1 (High, revenue): call earnings do not exist server-side.** `apps/calls/views.py::end_call` (line 112) stores client-supplied `tokens_deducted`/`tokens_earned` as inert columns (`apps/calls/models.py:53-55`); no `WalletService` operation debits a listener or credits a speaker for calls. Why: call billing was never wired into the wallet ledger after the Firestore helpers were removed. Expected: a `CALL_CHARGE`/`CALL_EARNING` operation pair (or one operation with two ledger entries, mirroring `send_gift`) computed from a server-trusted duration and a server-owned per-minute rate. Files: `apps/wallet/services.py`, `apps/wallet/models.py` (new `Kind` values), `apps/calls/views.py`. Test: service tests for exact-once debit/credit, insufficient-balance rejection leaving both wallets untouched, and idempotent end-call retries; endpoint tests asserting a client cannot dictate token amounts.
- **I2 (High, product/security): Razorpay checkout remains stubbed**, so the only crediting flows into listener wallets are the signup bonus, daily rewards and admin reconciliation. `lib/screens/payment_page.dart:69-95, 199-230` simulate success and show a pending-webhook dialog; `razorpay_flutter` is absent from `pubspec.yaml`. Expected: SDK checkout with success/cancel/error callbacks, `_onRazorpaySuccess` invoked for real, and success UI only after `POST /api/payments/verify/` confirms credit. Files: `pubspec.yaml`, `lib/screens/payment_page.dart`. Test: widget test driving the success callback against a stubbed `ApiService`; backend path is already covered by `apps/payments/tests.py`.
- **I3 (Medium, reconciliation): room/call audit tables stay empty.** `GoLiveScreen` (`lib/screens/speaker/go_live_screen.dart:44-49`) creates rooms only in Firestore; `ApiService.createRoom/endRoom/getLiveRooms` (`lib/services/api_service.dart:199-222`) have no callers. Expected: room start/end call the Django audit endpoints (gift totals can be snapshotted at end from the ledger, not from the client). Files: `lib/screens/speaker/go_live_screen.dart`, `lib/screens/speaker/speaker_dashboard.dart` (end-live action), `lib/services/api_service.dart`. Test: endpoint tests exist and pass; add a Flutter unit test pinning the create/end payload shape; verify ledger-derived `total_gifts_tokens` equals summed gift operations for the room.
- **I4 (Low, display): hardcoded monetary constants are duplicated in four places.** `lib/models/wallet_model.dart:25` (`?? 0.5`), `speaker_dashboard.dart:267,581`, `speaker_earnings_screen.dart:122,205-208` ("50%", "₹0.50", "₹500"), and `user_model.dart:59`. The server already sends `currency_per_token`; only the fallback and marketing copy are hardcoded. Expected: single constant for the fallback plus backend-sourced values elsewhere; copy strings derived from the wallet response. Test: extend `test/payment_contract_test.dart`-style parity tests to pin `currency_per_token == '0.50'` and minimum-withdrawal tokens (`1000`) against the backend serializers.
- **I5 (Low, display): INR rounding.** `speaker_dashboard.dart:267` uses `toStringAsFixed(0)`; odd token counts (e.g. 1 token → ₹0.50) render as ₹0/₹1 inconsistently with `speaker_earnings_screen.dart:122` (two decimals). Expected: one formatting helper. Test: pure Dart unit test on the helper.
- **I6 (Low, history pagination): `GET /api/wallet/transactions/` silently caps at 50** (`apps/wallet/views.py:91`) with no pagination fields; long histories silently truncate for both roles. Expected: cursor/page metadata or an explicit `has_more` flag. Test: endpoint test creating 60 entries asserting the truncation contract or pagination fields.

## 5. Gift transaction issues

Traced flow: `GiftPanel._sendGift` (`lib/screens/listener/gift_panel.dart:52-84`) → `ApiService.sendGift` (`lib/services/api_service.dart:208`, payload `{speaker_uid, room_id, gift_id, idempotency_key}`) → `apps/wallet/views.py::send_gift` → `WalletService.send_gift` (`apps/wallet/services.py:206-251`) → two ledger entries + Firestore animation publish.

Verified correct: sender debit of full catalog price, speaker credit of `tokens // 2` (`services.py:234`), platform retention of the other 50%, both wallets required active, insufficient balance raising `InsufficientBalance` → HTTP 409 surfaced as a snackbar in the panel, duplicate-key protection with counterparty/gift mismatch rejection, and dual transaction-history rows (sender token delta, speaker earning delta) — all asserted by `apps/wallet/tests.py` gift tests including the concurrent-overspend test (§10 caveat).

Issues:

- **G1 (Medium): platform commission is implicit.** The retained half is simply never credited; no commission ledger row or aggregate exists, so platform revenue is only derivable by summing gift operations and halving. Expected: either a third ledger entry kind (`COMMISSION`) or a documented derived-reporting rule. Files: `apps/wallet/services.py`, `apps/wallet/models.py` (`Kind`). Test: service test asserting sender debit == speaker credit + commission entry.
- **G2 (Medium, integrity): gift catalog duplication.** `lib/models/gift_model.dart:19-34` and `apps/wallet/catalog.py` must stay manually in sync; today they match exactly (16 gifts, same ids/tokens). Expected: parity test on the Flutter side (pattern already proven by the token-package parity test). Files: `test/` (new gift catalog parity test). Test: the test itself.
- **G3 (Low): room liveness depends on a client-created Firestore room doc** (`apps/wallet/views.py:152-161`). Rules prevent tampering with financial fields and gift subdocs, but a host deleting their own live room (`firestore.rules:69-70` permits host delete) mid-session makes the endpoint correctly reject further gifts — acceptable, though wiring the room audit API (Earnings-I3) would also remove this dependency for analytics. Test: none needed beyond existing endpoint tests.
- **G4 (Low, policy): any authenticated user may send gifts, including speakers**, and `room_id` is not part of the idempotency-mismatch check (`services.py:214-216` checks only counterparty and gift id). Expected: decide policy explicitly; if listener-only gifting is intended, add a role check in `send_gift`. Files: `apps/wallet/views.py` or `services.py`. Test: endpoint test asserting 403 for the disallowed role.

## 6. Withdrawal issues

Verified correct: role + KYC-approval + bank-detail-source gates (`apps/withdrawals/views.py:69-89`), server-side minimum of 1000 tokens / ₹500 (`apps/withdrawals/serializers.py:19-27`, mirrored client-side at `speaker_dashboard.dart:604,621`), atomic reservation with dual idempotency, exact-once refund/completion with ledger rows, KYC-status gating now backend-sourced (Phase 1B), and history rendering from `GET /api/withdrawals/history/`.

Issues:

- **W1 (High): KYC bank fields are all optional, so a payout request can carry unusable bank details.** `apps/kyc/serializers.py::KycSubmitSerializer` marks every field `required=False, allow_blank=True`; submission stores blanks, admin can still approve, and `_get_kyc_bank_details` (`views.py:39-51`) returns a truthy dict of empty strings, passing the `if not bank_details` gate (`views.py:83-89`). Expected: serializer rejects blank `aadhar_last4`, `pan_number`, `bank_name`, `bank_account_last4`, `ifsc_code` (UPI optional); withdrawal request additionally 403s when `bank_account_last4` and `upi_id` are both absent. Files: `apps/kyc/serializers.py`, `apps/withdrawals/views.py`. Test: endpoint tests — blank-field submit returns 400; withdrawal with approved-but-bankless KYC returns 403 and reserves nothing.
- **W2 (Medium, UX/audit): the submission response is discarded.** `speaker_dashboard.dart::_showWithdrawDialog` shows a fixed "Withdrawal request submitted." snackbar; the backend already returns amount, status and an "already recorded" message. Expected: render the returned `inr_amount`/status/idempotent flag. Files: `lib/screens/speaker/speaker_dashboard.dart` (withdraw success branch). Test: widget/unit test parsing the serializer payload into the snackbar string.
- **W3 (Medium, test debt): the withdrawals app suite is red (pre-existing).** Two failures detailed in §10 — a request test that omits the now-required `idempotency_key` and lacks the wallet fixture the hardened flow requires, and a history fixture that violates the model's non-null `wallet_operation`/`idempotency_key`. Files: `apps/withdrawals/tests.py:47-60, 91-99`. Expected: fixtures mirroring `apps/wallet/tests.py::WalletApiTests` (active wallet with earnings, idempotency keys, `WalletOperation` linkage). Test: the suite itself, run green.
- **W4 (Low): INR derivation is duplicated** — `services.py::reserve_withdrawal` computes `Decimal(token_amount) * Decimal('0.50')` (exact) while `apps/withdrawals/serializers.py:22-25` validates via `value * 0.5` float. Expected: one integer-paise/Decimal constant shared with the wallet module. Test: serializer edge test at exactly 1000 tokens.
- **W5 (Low): no user-facing cancellation**, though the model supports `CANCELLED` and refunds exist for failure only. Expected: either a cancel endpoint with exact-once refund or an explicit decision to keep cancellation admin-only. Files: `apps/withdrawals/` (urls/views), admin actions. Test: endpoint test for cancel-then-refund once.

## 7. Backend API and database issues

- **B1 (High): no Django migrations exist for any app.** `apps/users`, `apps/wallet`, `apps/payments`, `apps/withdrawals`, `apps/kyc`, `apps/rooms`, `apps/calls` contain no `migrations/` directory (directory listing verified). Test/`syncdb`-style table creation works only because every model is new; any future column change will silently fail to apply on existing databases, including production Postgres. Expected: `makemigrations` for all seven apps, committed, and a deploy step running `migrate`. Files: new `apps/*/migrations/0001_initial.py`, `deploy.sh`. Test: `manage.py migrate` on a scratch empty DB, then `manage.py test` across all apps.
- **B2 (High, authorization): a client can still self-assign the speaker role once.** `apps/users/views.py:51-59` blocks role changes only when `role_initialized` is already true; any authenticated user whose registration sync never ran can `PUT /api/users/me/ {"role":"speaker"}` and lock it in. Financial exposure is contained (wallet/KYC gates still apply), but speaker-only abilities (room creation, withdrawals path) become reachable. Expected: role assignment only from a trusted flow (server-side decision at user provisioning, or an explicit admin action); `role` should leave `UserUpdateSerializer` (`apps/users/serializers.py::UserUpdateSerializer`). Files: `apps/users/views.py`, `apps/users/serializers.py`, registration caller in `lib/screens/user_registration_screen.dart` (switch to a dedicated `POST /api/users/me/role/` or drop client-sent role). Test: endpoint test asserting a listener cannot become speaker via the profile API, while the registration-time provisioning path still sets it.
- **B3 (Medium): wallet activation for new users depends on one env var.** `apps/wallet/views.py:51-79` activates the signup bonus only when `WALLET_SIGNUP_BONUS_FROM` is set and the Firebase account was created on/after it (`settings.py:201-202`, `.env.example` documents the empty default). Unset ⇒ every new wallet stays `pending_review`, which locks gifting, rewards and withdrawals behind admin reconciliation. Expected: an explicit deployment checklist item plus a startup/`manage.py shell` probe that fails loudly when the var is intentionally enabled-but-malformed; consider a default cutoff equal to the deploy date. Files: `bondly_backend/settings.py`, `apps/wallet/views.py`, deploy docs. Test: view tests covering unset cutoff (stays pending), past cutoff (activates), and malformed cutoff (503) — the first two already exist in spirit via wallet tests; add the malformed case.
- **B4 (Medium): production posture defaults.** `settings.py:17` defaults `DEBUG=True`, line 156 sets `CORS_ALLOW_ALL_ORIGINS = True` under DEBUG, and the secret-key fallback is the insecure literal. Not wallet logic, but they gate a safe financial deployment. Expected: fail-closed env parsing in production. Files: `bondly_backend/settings.py`. Test: a settings unit test asserting production-mode refusal when DEBUG/SECRET_KEY placeholders are present.
- **B5 (Medium, test debt): the calls app suite is red (pre-existing).** See §10 — both failures are test-side: an ineffective patch target and Django's forced `DEBUG=False` during tests defeating the stub-token branch. Files: `apps/calls/tests.py:24-52`, `apps/calls/agora_token.py:41-49`, `apps/calls/views.py:77-79`. Expected: patch `apps.calls.views.build_rtc_token` and/or inject credentials via `override_settings`. Test: the suite itself, run green.
- **B6 (Low): stale docstrings.** `apps/users/models.py` and `apps/payments/models.py` still narrate Firestore-side token crediting; `apps/kyc/models.py`/`apps/calls/models.py` narrate Firestore write-backs that no longer occur. Files: those four files. Test: none (comment-only).
- **B7 (Low): duplicate DRF-permission plumbing and response envelopes** across apps are consistent but hand-rolled; fine at current scale, noted only for future consolidation.

## 8. Security vulnerabilities

- **S1 (High): role self-assignment window** — B2 above; the only remaining privilege escalation reachable by an authenticated client.
- **S2 (High): blank-bank-detail KYC can reach payout reservation** — W1 above; not a balance-loss bug (reservation is atomic and refundable) but it enables unprocessable payouts and weakens the KYC control.
- **S3 (Medium): Firestore room `participants` is client-settable to arbitrary values by any signed-in user** (`firestore.rules:64-69` allows a `participants`-only update for everyone), enabling fake viewer counts; financial room fields are properly protected (rules lines 23-72; asserted by `firestore-tests/firestore.rules.test.js:36-43`). Expected: restrict participant-count changes to `increment`-style validation or move join/leave counting server-side. Files: `firestore.rules`. Test: rules unit test asserting an arbitrary `participants: 99999` write fails while `FieldValue.increment`-equivalent semantics are allowed.
- **S4 (Medium): bearer tokens can transit cleartext HTTP** when `BONDLY_API_URL` points at an `http://` host (I1). Expected: enforce HTTPS outside debug builds. Files: `lib/services/api_service.dart`. Test: URL-scheme assertion unit test.
- **S5 (Low): rules naming smell.** The catch-all `match /{financialCollection}/{document=**}` block (`firestore.rules:119-121`) reads as if it enumerated financial collections; as written it is a never-allow block and is harmless, but it invites future edits that wrongly assume per-collection semantics. Expected: comment or enumerate the intended collections explicitly. Test: existing rules tests suffice.
- Positive verifications (no finding): webhook HMAC fails closed when the secret is unset (503, `apps/payments/views.py:271-279`); verify path re-fetches the payment at Razorpay and checks captured status/amount/currency before crediting (`views.py:160-236`); payment amounts/tokens derive solely from the server catalog (`views.py:83-145`, `apps/payments/catalog.py`), with client-supplied amount/token fields ignored (tested); wallet balances are hidden while `pending_review` (`apps/wallet/views.py:31-40`); Firestore financial-field and gift-subdoc writes are denied to clients (rules + rules tests); no hardcoded secrets exist in tracked source (`.env.example` holds placeholders only).

## 9. Flutter UI and API integration issues

- **F1 (High): payment checkout stub** — Earnings-I2 above; the sole blocker between a paying user and the (already correct) credit path.
- **F2 (Medium): calls and room APIs unused** — Earnings-I1/I3 above; `call_screen.dart` still logs calls to Firestore only (`lib/services/firestore_service.dart:234-253`, including `totalCalls`/`totalMinutes` increments at lines 250-251) and never requests a server Agora token, so call billing and audit are unreachable regardless of backend readiness.
- **F3 (Medium): response-payload fragility** — Listener-I2 above (list/HTML/`detail` bodies).
- **F4 (Low): dead financial UI/model surface** — Listener-I4 above (`profile_screen.dart:39,482`; `user_model.dart:14-18,59`; `connect_screen.dart` likewise unrouted).
- **F5 (Low): duplicate catalogs/constants** — Gift-G2, Earnings-I4/I5.
- Verified good: gift panel affordability pre-check against the live wallet snapshot (`gift_panel.dart:232-233`), retry-preserving idempotency keys for gifts and withdrawals, wallet refresh after reward claims and Add-Tokens return, fail-closed KYC/withdrawal gating, and per-error snackbars for 409 insufficient-balance and locked-wallet cases.

## 10. Tests executed and their actual results

Executed during this audit (commands run verbatim in this workspace):

1. `python manage.py test apps.withdrawals apps.calls apps.rooms -v 2` — **19 tests: 15 passed, 3 failures, 1 error (all pre-existing; these suites had never been run here before this audit).**
   - `apps.withdrawals.tests.WithdrawalRequestTest.test_speaker_with_kyc_can_request` — FAIL, `AssertionError: 400 != 201` (`apps/withdrawals/tests.py:54`). The test posts only `token_amount` (`tests.py:51`), omitting the now-required `idempotency_key`, and creates no wallet, so the hardened flow correctly rejects it. The equivalent happy path is covered and green in `apps/wallet/tests.py::WalletApiTests::test_withdrawal_reserves_funds_and_is_idempotent`.
   - `apps.withdrawals.tests.WithdrawalHistoryTest.test_history_returns_list` — ERROR, `sqlite3.IntegrityError: NOT NULL constraint failed: withdrawals.wallet_operation_id` at `tests.py:96`: the fixture creates a `Withdrawal` without the now-mandatory `wallet_operation`/`idempotency_key`.
   - `apps.calls.tests.AgoraTokenTest.test_token_generated_for_valid_request` and `...test_call_session_created_in_db` — FAIL (`503 != 201`; no session row). Root cause is test-side: the suites patch `apps.calls.agora_token.build_rtc_token` (`apps/calls/tests.py:24,40`), but the view imported the symbol directly (`apps/calls/views.py:21,77`), so the patch never applies; and because Django forces `DEBUG=False` under the test runner, the stub-token branch in `agora_token.py:41-49` does not trigger, so the missing credentials raise `ValueError` → 503.
   - All rooms tests, withdrawal gate tests (role/KYC/minimum), call end/authorization and recent-calls tests: pass.
2. `python manage.py test apps.payments apps.kyc apps.users apps.wallet -v 1` — **56 tests: OK, 1 skipped.** The skip is `apps/wallet/tests.py::WalletConcurrencyTests.test_concurrent_gifts_cannot_overspend`, skipped because the local SQLite test database does not support `SELECT FOR UPDATE` — a stated environment limitation; that test must run against PostgreSQL (CI/prod-like) to execute at all.
3. `flutter test` — **28/28 passed** (payment-contract, KYC-status/gating, daily-reward parsing/gating suites; the daily-reward run includes the empty-payload fail-closed case).
4. `flutter analyze` — **exit code 1 with two `info`-level lints only**, both pre-existing and unchanged across Phases 1A-1C: `use_build_context_synchronously` at `lib/screens/speaker/speaker_dashboard.dart:639` and `:641` (inside the withdrawal dialog's async submit handler). No errors or warnings in any file touched by this audit's scope. One earlier `flutter analyze` invocation hit a tool-level timeout; the completed run cited here finished in ~19s.
5. Firestore rules unit tests (`firestore-tests/firestore.rules.test.js`) were **inspected but not executed** in this audit (running them would install/use the local emulator toolchain; the strict read-only mandate ruled it out). Their assertions cover exactly the financial-field, gift-subdoc, `kyc_requests`, role-change and chat-participant denials this audit relies on; treat rules enforcement as code-verified, not execution-verified.

Newly discovered problems vs. pre-existing failures: every code-level finding in §§3-9 was surfaced by this audit (several were latent and only became observable once the never-run withdrawal/calls suites were executed). No failure was introduced by audit activity itself, since no source changed.

## 11. Issue index (file:line)

| ID | Severity | Location |
|---|---|---|
| Listener-I1 | High | `lib/services/api_service.dart:21` |
| Listener-I2 | Medium | `lib/services/api_service.dart:130` (and `_handleResponse` body) |
| Listener-I3 | Low | `lib/screens/listener/listener_home.dart` (`_buildWalletChip`), `lib/screens/listener/listener_profile_screen.dart` |
| Listener-I4 | Low | `lib/screens/profile_screen.dart:39,482`; `lib/models/user_model.dart:14-18,59` |
| Earnings-I1 | High | `apps/calls/views.py:112`; `apps/calls/models.py:53-55`; `apps/wallet/services.py` |
| Earnings-I2 | High | `lib/screens/payment_page.dart:69-95,199-230`; `pubspec.yaml` |
| Earnings-I3 | Medium | `lib/screens/speaker/go_live_screen.dart:44-49`; `lib/services/api_service.dart:199-222`; `apps/rooms/models.py` |
| Earnings-I4 | Low | `lib/models/wallet_model.dart:25`; `speaker_dashboard.dart:267,581`; `speaker_earnings_screen.dart:122,205-208` |
| Earnings-I5 | Low | `speaker_dashboard.dart:267` vs `speaker_earnings_screen.dart:122` |
| Earnings-I6 | Low | `apps/wallet/views.py:91` |
| Gift-G1 | Medium | `apps/wallet/services.py:234-249` |
| Gift-G2 | Medium | `lib/models/gift_model.dart:19-34` vs `apps/wallet/catalog.py` |
| Gift-G3 | Low | `apps/wallet/views.py:152-161`; `firestore.rules:69-70` |
| Gift-G4 | Low | `apps/wallet/services.py:214-216`; `apps/wallet/views.py::send_gift` |
| Withdrawal-W1 | High | `apps/kyc/serializers.py::KycSubmitSerializer`; `apps/withdrawals/views.py:39-51,83-89` |
| Withdrawal-W2 | Medium | `lib/screens/speaker/speaker_dashboard.dart` (withdraw success branch) |
| Withdrawal-W3 | Medium | `apps/withdrawals/tests.py:47-60,91-99` |
| Withdrawal-W4 | Low | `apps/withdrawals/serializers.py:22-25`; `apps/wallet/services.py::reserve_withdrawal` |
| Withdrawal-W5 | Low | `apps/withdrawals/models.py` (CANCELLED), admin/views |
| Backend-B1 | High | `apps/*/` (no `migrations/`); `deploy.sh` |
| Backend-B2 | High | `apps/users/views.py:51-59`; `apps/users/serializers.py::UserUpdateSerializer` |
| Backend-B3 | Medium | `apps/wallet/views.py:51-79`; `settings.py:201-202`; `.env.example` |
| Backend-B4 | Medium | `settings.py:17,155-158` |
| Backend-B5 | Medium | `apps/calls/tests.py:24-52`; `apps/calls/agora_token.py:41-49`; `apps/calls/views.py:21,77-79` |
| Backend-B6 | Low | `apps/users/models.py`, `apps/payments/models.py`, `apps/kyc/models.py`, `apps/calls/models.py` docstrings |
| Security-S1 | High | = Backend-B2 |
| Security-S2 | High | = Withdrawal-W1 |
| Security-S3 | Medium | `firestore.rules:64-69` |
| Security-S4 | Medium | = Listener-I1 |
| Security-S5 | Low | `firestore.rules:119-121` |
| Flutter-F1/F2/F3/F4/F5 | — | cross-references to Earnings-I2, Earnings-I1/I3, Listener-I2, Listener-I4, Gift-G2/Earnings-I4-I5 |

## 12. Severity classification

- **Critical:** none. No double-credit, double-debit, unsigned-webhook, client-controlled-pricing, or client-writable-balance path exists in the current tree; each such property is enforced in code and asserted by an executed test.
- **High:** Listener-I1, Earnings-I1, Earnings-I2, Withdrawal-W1, Backend-B1, Backend-B2 (≡ Security-S1/S2/S4).
- **Medium:** Listener-I2, Earnings-I3, Gift-G1, Gift-G2, Withdrawal-W2, Withdrawal-W3, Backend-B3, Backend-B4, Backend-B5, Security-S3.
- **Low:** Listener-I3, Listener-I4, Earnings-I4, Earnings-I5, Earnings-I6, Gift-G3, Gift-G4, Withdrawal-W4, Withdrawal-W5, Backend-B6, Security-S5.

## 13. Recommended fixes, in implementation order

Each entry: what/why/expected/files/tests — the "why" for every item is stated inline in §§3-9 above, so only deltas are repeated here.

1. **Backend-B1 — generate and commit initial migrations for all seven apps.** Why first: every later schema-bearing fix (commission kind, call-billing kinds, KYC field constraints) needs a migration baseline to land safely. Test: empty-database `migrate` + full `manage.py test` sweep on SQLite, plus the same on PostgreSQL to un-skip the concurrency test.
2. **Withdrawal-W1 / Security-S2 — harden KYC and payout bank-detail validation.** Files: `apps/kyc/serializers.py`, `apps/withdrawals/views.py`, `apps/kyc/admin.py` (block approving blank-bank records). Tests: blank-submit → 400; approved-but-bankless withdrawal → 403 with no reservation; happy path unchanged.
3. **Backend-B2 / Security-S1 — close the role self-assignment window.** Files: `apps/users/serializers.py`, `apps/users/views.py`, `lib/screens/user_registration_screen.dart` (provisioning moves to a dedicated trusted endpoint or server-side default derived at user creation). Tests: listener→speaker via profile API → 403; registration provisioning still yields the chosen role; existing role-lock tests stay green.
4. **Withdrawal-W3 and Backend-B5 — repair the stale withdrawals/calls suites.** Files: `apps/withdrawals/tests.py`, `apps/calls/tests.py` (patch `apps.calls.views.build_rtc_token`; use `override_settings` for Agora credentials or keep the DEBUG stub reachable). Tests: both suites green under `manage.py test`, keeping every hardened-gate assertion.
5. **Earnings-I1 — implement server-authoritative call billing.** Files: `apps/wallet/models.py` (new operation kinds), `apps/wallet/services.py` (`charge_call`, mirroring `send_gift`'s locking/idempotency), `apps/calls/views.py` (`end_call` computes charges server-side from session duration and a server-owned rate; reject client token figures), then Flutter wiring (see step 7). Tests: service tests for exact-once debit/credit, insufficient-balance no-op, idempotent end-call; endpoint tests for amount-authority and participant authorization.
6. **Earnings-I2 / Flutter-F1 — integrate Razorpay checkout.** Files: `pubspec.yaml`, `lib/screens/payment_page.dart` (activate callbacks; keep success UX gated on `/verify/`). Tests: widget test for success/cancel/error callbacks with a stubbed API client; keep `test/payment_contract_test.dart` guards.
7. **Earnings-I3 + Flutter-F2 — wire rooms/calls APIs into Flutter flows** (`GoLiveScreen` create+end via `ApiService`; dashboard "End Live" action; call screen obtains Agora token and calls `end_call`). Tests: payload-shape unit pins; endpoint suites already exist. Do this only after step 5 lands so call-end has real billing behind it.
8. **Listener-I1 + Security-S4 + Listener-I2 — API base URL enforcement and response-parser hardening.** Files: `lib/services/api_service.dart`. Tests: URL scheme/unit tests; parser tests for list/HTML/`detail` bodies.
9. **Backend-B3 + Backend-B4 — deployment posture.** Files: `settings.py`, deploy docs/scripts. Tests: settings/env fail-closed unit tests; wallet-activation cutoff matrix including malformed values.
10. **Display and debt cleanup (Low batch):** Earnings-I4/I5, Earnings-I6, Gift-G1 (explicit commission ledger row), Gift-G2 (gift-catalog parity test), Gift-G4 (gift role policy), Withdrawal-W2 (surface response), Withdrawal-W4/W5, Listener-I3/I4, Security-S3 (rules participant tightening), Security-S5, Backend-B6. Each carries the tests named at its §3-§9 entry.

Approval of any subset of the above is required before implementation begins; none of it has been started in this read-only phase.

---

# Addendum — Phase 2A execution record (2026-12-16)

Scope implemented: audit item **Backend-B1** (database foundation) plus the two test repairs explicitly tied to it (**Withdrawal-W3** partially, **rooms schema-contract tests** new). No Flutter files, Razorpay code, call billing, or unrelated business logic were touched; nothing committed, pushed, deployed, or migrated against any existing database.

## Migration files created (all generated via `manage.py makemigrations`, then read line-by-line)

- `bondly_backend/apps/users/migrations/__init__.py` + `0001_initial.py`
- `bondly_backend/apps/wallet/migrations/__init__.py` + `0001_initial.py`
- `bondly_backend/apps/payments/migrations/__init__.py` + `0001_initial.py`
- `bondly_backend/apps/withdrawals/migrations/__init__.py` + `0001_initial.py`
- `bondly_backend/apps/kyc/migrations/__init__.py` + `0001_initial.py`
- `bondly_backend/apps/rooms/migrations/__init__.py` + `0001_initial.py`
- `bondly_backend/apps/calls/migrations/__init__.py` + `0001_initial.py`

## Models covered and verified inside those migrations

- `users`: `BondlyUser` (unique indexed `firebase_uid`, role/KYC-status choices with defaults, `role_initialized`), `DailyRewardLog` (`unique_together ('user','reward_date')`, CASCADE user FK).
- `wallet`: `Wallet` (OneToOne user; `PositiveBigIntegerField` token/earning/withdrawn balances; status choices default `pending_review`), `WalletOperation` (unique `idempotency_key`, PROTECT user/counterparty FKs, JSON metadata, all eight `kind` choices), `WalletTransaction` (BigInteger deltas, positive balance-after snapshots, PROTECT FKs) with `uniq_wallet_operation_entry` plus the three non-negative check constraints, `WalletReconciliation` (OneToOne wallet, PROTECT `reviewed_by` → `auth.User`).
- `payments`: `Payment` (unique `razorpay_order_id`, callable `uuid4` default for unique `idempotency_key`, server-owned token/bonus/amount-paise columns, `tokens_credited`, partial unique `uniq_nonempty_razorpay_payment_id`).
- `withdrawals`: `Withdrawal` (required OneToOne `wallet_operation` PROTECT link, required `idempotency_key`, exact Decimal(10,2) `inr_amount`, bank-detail snapshots, status choices, composite unique `uniq_withdrawal_user_idempotency`).
- `kyc`: `KycRequest` (OneToOne user CASCADE, masked identity/bank columns, status choices, review fields).
- `rooms`: `Room` (host FK SET_NULL, audit snapshot columns, **new partial unique `uniq_nonempty_rooms_firestore_id`** replacing the previous field-level `unique=True` on a blank-defaulted column).
- `calls`: `CallSession` (unique `channel_name`, caller/callee SET_NULL FKs, duration/token audit columns, status choices).

## Schema correction authored with the baseline

`apps/rooms/models.py:29` previously declared `firestore_id = CharField(unique=True, blank=True, default='')`; because rooms are routinely created through `POST /api/rooms/` before any Firestore room document exists, a second blank-ID row would violate uniqueness. The field-level unique was replaced by `UniqueConstraint(fields=['firestore_id'], condition=~Q(firestore_id=''))` (`apps/rooms/models.py` Meta), matching the payments pattern, so real Firestore IDs stay unique while blanks may repeat. Behavior for existing create-room calls is preserved, not changed.

## Migration dependencies and execution order (verified from the generated files)

- `users.0001` — no app dependencies.
- `wallet.0001` — depends on `users.0001` and `migrations.swappable_dependency(AUTH_USER_MODEL)` (for `WalletReconciliation.reviewed_by`).
- `payments.0001`, `kyc.0001`, `rooms.0001`, `calls.0001` — each depends on `users.0001`.
- `withdrawals.0001` — depends on `users.0001` and `wallet.0001` (FK + OneToOne into `wallet.WalletOperation`).
- `manage.py makemigrations --check --dry-run` reports "No changes detected", confirming models and migrations are in sync and no app was missed.

## Tests actually executed (fresh test databases built through the new migrations)

1. `python manage.py makemigrations --check --dry-run` — **exit 0, "No changes detected."**
2. `python manage.py check` — **exit 0, "System check identified no issues (0 silenced)."**
3. `python manage.py test apps.wallet apps.payments apps.withdrawals apps.users apps.kyc -v 1` — **62 tests: OK (1 skipped).** The count rises from the audit's 56 because the withdrawals suite is now green (its two stale fixtures were repaired — see "Files modified") and the wallet/kyc/users/payments suites remain fully green on the migrated schema. The single skip remains `test_concurrent_gifts_cannot_overspend` (SQLite lacks `SELECT FOR UPDATE`; PostgreSQL run still required).
4. `python manage.py test apps.rooms apps.calls -v 1` — **15 tests: rooms 7/7 pass (including two new schema-contract tests), calls 6/8 pass with the same two pre-existing Agora-token failures** documented in audit §10 (ineffective patch target `apps.calls.agora_token.build_rtc_token` vs the view's direct import, plus `DEBUG=False` under the test runner defeating the stub-token branch). These are test-side defects deliberately deferred per Phase 2A's "no unrelated changes" rule; call billing itself remains untouched.
5. `python manage.py showmigrations users wallet payments withdrawals kyc rooms calls` — all seven apps list `[ ] 0001_initial` as pending against the checked-out `db.sqlite3`, which was **not** migrated, modified, backed up over, or deleted; no `--fake` or `--fake-initial` was run anywhere.

## Unresolved database compatibility risks (explicit, for your review — nothing destructive was attempted)

1. **Existing databases already contain these tables** (they were created test-runner/syncdb-style before migrations existed). Running plain `migrate` against them will fail on `CREATE TABLE`. Sanctioned adoption path, to be executed only after a backup and schema diff on the target: `python manage.py migrate --fake-initial users wallet payments withdrawals kyc rooms calls` — Django's `--fake-initial` fakes each initial migration only after verifying every table it creates already exists, and still executes the separate `AddConstraint` operations, so the wallet/withdrawals/payments/rooms unique and check constraints do get created. This was **not** run against `db.sqlite3`, EC2, or any other database.
2. **Legacy unique index on `rooms.firestore_id`.** Any pre-migration database created from the old model carries a full UNIQUE constraint on `firestore_id` (blanks included), which will still reject a second blank-ID room even after `--fake-initial`. Remediating it requires dropping that legacy index and creating the partial one: on PostgreSQL, `DROP INDEX`/`ALTER TABLE ... DROP CONSTRAINT` on `rooms.firestore_id` then re-running the constraint's index creation (or a follow-up migration containing `AlterUniqueTogether`-equivalent `RemoveConstraint`/`AddConstraint` pair authored for existing DBs); on SQLite this needs a table rebuild (Django's atomic SQLite ALTER support handles rebuild migrations since 4.2 when expressed as model-state changes). Because no such database was touched, this remains a documented risk with a proposed remedy, not an applied fix.
3. **PostgreSQL validation outstanding.** All verification above ran on SQLite; the concurrency overspend test stays skipped and partial-index behavior under Postgres (including the new rooms constraint) should be exercised in CI/Postgres before treating B1 as fully closed.
4. **Calls-suite failures persist** (pre-existing, test-side) — fold their repair into the next phase alongside the role-policy and KYC-bank hardening items (audit §13 steps 2-4).

## Files modified in Phase 2A

- New: the seven `apps/*/migrations/__init__.py` and seven `apps/*/migrations/0001_initial.py` files listed above (plus their `__pycache__` byproducts).
- `bondly_backend/apps/rooms/models.py` — `firestore_id` unique moved from the field to a partial `UniqueConstraint` (schema-only correction described above).
- `bondly_backend/apps/withdrawals/tests.py` — repaired the two stale fixtures: the request test now posts `idempotency_key` and provisions an active wallet with 2000 earning tokens (also asserting the reservation reduces earnings to 1000 and links the `WITHDRAWAL_RESERVE` operation); the history fixture now creates the mandatory `WalletOperation`/`idempotency_key`/exact `Decimal` amount.
- `bondly_backend/apps/rooms/tests.py` — added `RoomFirestoreIdUniquenessTest` (multiple blank-ID rooms allowed; duplicate non-empty Firestore ID raises `IntegrityError`).
- `BONDLY_PHASE_2_WALLET_EARNINGS_AUDIT.md` — this addendum.
- Explicitly not modified: any Flutter file, Razorpay/payment business logic, call billing, wallet/withdrawal/KYC services or views, `db.sqlite3`, Firestore rules, and every other pre-existing uncommitted change.

Phase 2A stops here pending your review; Phase 2B (audit §13 steps 2-4: KYC/bank-detail validation, role self-assignment closure, calls-suite repair) has not been started.

