# Bondly Razorpay Completion Report

## Official documentation

- Razorpay webhook signature validation:
  https://razorpay.com/docs/webhooks/validate-test
- Razorpay payment status recovery and missed callbacks:
  https://razorpay.com/docs/payments/payment-gateway/payment-status-recovery/
- Razorpay server integrations:
  https://razorpay.com/docs/payments/server-integration
- Razorpay test mode and test transactions:
  https://razorpay.com/docs/payments/payments/test-card-details.md

## Implementation status

- Django creates Razorpay orders using `apps/payments/catalog.py`.
- Flutter never sends price or token quantities.
- Flutter uses `razorpay_flutter` and opens the native Razorpay checkout.
- Django verifies checkout signatures using HMAC-SHA256 over
  `razorpay_order_id|razorpay_payment_id`.
- Django independently fetches captured payments and verifies:
  payment ID, order ID, amount, and INR currency.
- Django creates wallet credits only after captured-payment verification.
- Wallet credits use an atomic, unique `payment:<payment-id>` operation.
- Duplicate verification, duplicate webhook delivery, and duplicate payment IDs
  are prevented.
- Webhook replay protection records Razorpay event IDs.
- Failed and authorized payments update status without credit.
- SDK cancellation/failure is sent to `/api/payments/cancel/`.
- Flutter refreshes `/api/wallet/` after backend verification succeeds.

## Test results

- Payment API tests: 22 passed.
- Full Django suite: 132 passed, 1 skipped.
- Flutter static analysis: payment changes compile after final doc-comment fix.
- Flutter tests: 31 passed.

## Remaining real-integration verification

A real Razorpay Test-mode transaction was not performed because credentials and
a Razorpay Dashboard account are not available locally.

The integration must still be verified with:

1. Razorpay test API key and secret.
2. A public webhook URL.
3. Test-mode webhook secret.
4. One real Razorpay sandbox checkout.
5. A confirmed captured payment.
6. A wallet refresh and duplicate callback/retry test.

Do not claim real payments work until those checks pass.
