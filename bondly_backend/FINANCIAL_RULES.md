# Bondly Financial Rules & Ledger Invariants

This document is the single authoritative specification for all monetary, token, and earnings flows in Bondly.

## 1. Core Architectural Invariants

1. **Single authoritative ledger:** All balance mutations happen exclusively inside `bondly_backend/apps/wallet/services.py` (`WalletService`) using `django.db.transaction.atomic()` and deterministic `select_for_update()` row ordering (`_lock_wallets`).
2. **Non-negative balances:** `Wallet.token_balance`, `Wallet.earning_balance`, `Wallet.total_withdrawn_tokens` are `PositiveBigIntegerField`s, and every `WalletTransaction` row enforces `token_balance_after >= 0`, `earning_balance_after >= 0`, and `total_withdrawn_after >= 0` at the database level via `CheckConstraint`s.
3. **Immutable append-only history:** Every `WalletOperation` has a globally unique `idempotency_key` and produces one `WalletTransaction` per affected wallet (`UniqueConstraint(fields=['operation', 'wallet'])`).
4. **No client-authoritative writes:** Flutter and Firestore rules (`firestore.rules`) strictly prohibit client writes to balances, earnings, commissions, gift subcollections, payment statuses, or `kyc_requests`. Legacy `UserModel` financial fields were removed.

## 2. Valuation & Revenue Split Constants

Defined in `bondly_backend/apps/wallet/constants.py`:

- **Token-to-INR conversion:** `CURRENCY_PER_TOKEN = Decimal('0.50')` (1 token = ₹0.50).
- **Minimum withdrawal:** `MINIMUM_WITHDRAWAL_TOKENS = 1000` (₹500.00).
- **Speaker / Platform split:** `SPEAKER_REVENUE_SHARE_PERCENT = 70` (speaker receives `floor(tokens * 70 / 100)` earning tokens; platform retains the remainder as commission).

## 3. Complete 10-Stage Financial Lifecycle

1. **Token purchase order creation (`POST /api/payments/create-order/`)**
   - Client sends `{package_id, idempotency_key}` only.
   - Server looks up price (`amount_paise`), base `tokens`, and `bonus_tokens` exclusively from `apps/payments/catalog.py`.
   - Duplicate retries with the same `(user, idempotency_key)` and `package_id` return the existing order; mismatched `package_id` returns `409 Conflict`.
2. **Wallet credit (`POST /api/payments/webhook/` & `POST /api/payments/verify/`)**
   - Webhook requires `RAZORPAY_WEBHOOK_SECRET` (fails closed with `503` if unset) and constant-time HMAC-SHA256 verification.
   - Client `/verify/` verifies HMAC-SHA256 signature AND re-fetches payment from Razorpay to confirm `status == 'captured'`, matching `order_id`, `amount_paise`, and `INR` currency.
   - Wallet credit uses `WalletService.credit_payment` with idempotency key `payment:<payment.pk>`, guaranteeing exact-once credit even if webhook and verify arrive concurrently or repeat.
   - Failed/pending payments (`payment.failed`, `payment.authorized`) update `Payment.status` without crediting tokens.
3. **Gift sending (`POST /api/wallet/gifts/`)**
   - Client sends `{speaker_uid, room_id, gift_id, idempotency_key}`.
   - Server validates gift price from `apps/wallet/catalog.py`, verifies live room ownership in Firestore (failing closed with `503` on Firebase outage without mutating balances), locks both wallets in `pk` order, and requires both wallets to be `active`.
   - Sender `token_balance` is debited by `gift.tokens` atomically; insufficient balance returns `409 Conflict`.
   - Firestore gift animation publication runs after commit; if Firestore fails, the Django ledger commit remains intact (`animation_published: false`) and retries with the same `idempotency_key` do not double-charge.
   - A committed gift retry bypasses live-room revalidation and only retries the deterministic Firestore publication. The operation is also rejected if the retry changes speaker, gift, or room, preventing a key from being reused for another gift.
4. **Speaker earnings**
   - Credited atomically to `speaker.wallet.earning_balance` on verified gift (70%) and verified call billing (70% when `CALL_BILLING_ENABLED=True`).
   - `token_balance` (spendable) and `earning_balance` (withdrawable) are strictly separated.
5. **One-to-one calls (`POST /api/calls/agora-token/`, `/join/`, `/connect/`, `/end/`)**
   - Call pricing is **disabled by default** (`CALL_BILLING_ENABLED=False`) because per-minute pricing has not yet been formally approved in product/UI. Configurable dev defaults (`CALL_AUDIO_TOKENS_PER_MIN=10`, `CALL_VIDEO_TOKENS_PER_MIN=20`) live in Django settings/env.
   - Call duration is computed solely from server-side timestamps (`connected_at` to `ended_at`); client-submitted durations and token amounts are ignored.
   - When `CALL_BILLING_ENABLED=True`, `WalletService.charge_call` uses idempotency key `call:<session.pk>` and settles safely up to `caller_wallet.token_balance` without allowing negative balances or duplicate billing.
6. **Platform commission**
   - Retained platform share (`tokens - speaker_share`) is never credited to any user wallet and is recorded explicitly in `WalletOperation.metadata['platform_commission']`.
7. **Withdrawal request (`POST /api/withdrawals/request/`)**
   - Requires `user.is_speaker`, `user.is_kyc_approved`, an `APPROVED` `KycRequest` passing `is_kyc_bank_details_valid` (account holder name, bank name, last-4 digits, valid IFSC, optional valid UPI), and `token_amount >= 1000`.
8. **Balance reservation (`WalletService.reserve_withdrawal`)**
   - Atomically debits `earning_balance` by `token_amount` with idempotency key `withdrawal:<user.pk>:<idempotency_key>` and creates `Withdrawal(status='pending')` linked `OneToOne` to `WalletOperation`.
9. **Withdrawal processing (Django Admin actions)**
   - `pending` -> `processing` -> `completed` (`WalletService.complete_withdrawal`, idempotency key `withdrawal-complete:<pk>`, increments `total_withdrawn_tokens`).
10. **Failure / refund handling (`WalletService.fail_withdrawal`)**
   - Transitions `pending`/`processing` -> `failed` and atomically refunds `earning_balance` by `token_amount` with idempotency key `withdrawal-refund:<pk>`. Completed or cancelled withdrawals cannot be refunded or completed twice.
11. **Transaction history (`GET /api/wallet/transactions/`)**
    - Returns ordered `WalletTransaction` entries joined with `WalletOperation` (`kind`, `token_delta`, `earning_delta`, `withdrawn_delta`, `*_balance_after`, `reference_id`, `metadata`, `created_at`).
