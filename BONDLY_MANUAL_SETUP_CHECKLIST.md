# Bondly Manual Setup Checklist

## Developer actions required

- [ ] Create or select a Firebase project and enable Email/Password auth.
- [ ] Add the Android/iOS/web application configuration to Firebase.
- [ ] Deploy `firestore.rules` with Firebase CLI or Console.
- [ ] Test Firestore rules in the emulator and verify users cannot write `role`.
- [ ] Create a Firebase service account or configure the individual
      `FIREBASE_*` environment variables.
- [ ] Create an Agora project and obtain the App ID and App Certificate.
- [ ] Configure and test Agora webhook/event notification authentication.
- [ ] In Agora Console, enable **Notifications** for the RTC project.
- [ ] Add `https://<your-backend>/api/calls/agora-notifications/` as the HTTPS callback.
- [ ] Copy the Agora Notification Customer Secret into `AGORA_CUSTOMER_SECRET`.
- [ ] Keep `AGORA_CUSTOMER_KEY` populated if used by the deployed Agora account setup.
- [ ] Decide and approve the final call billing policy.
- [ ] Keep `CALL_BILLING_ENABLED=False` until trusted call evidence exists.
- [ ] Create Razorpay sandbox or live account credentials.
- [ ] Add `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and
      `RAZORPAY_WEBHOOK_SECRET`.
- [ ] Configure the Razorpay webhook endpoint and verify duplicate deliveries.
- [ ] Run a real Razorpay sandbox payment and capture verification.
- [ ] Generate Razorpay Test API Key ID and Key Secret.
- [ ] Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and
      `RAZORPAY_WEBHOOK_SECRET` on the backend.
- [ ] Configure a test-mode webhook for `payment.authorized`,
      `payment.failed`, and `payment.captured` to
      `https://<your-backend>/api/payments/webhook/`.
- [ ] In Test mode, complete at least one Razorpay Checkout transaction.
- [ ] Confirm the payment record becomes `completed`, tokens are credited once,
      and the Flutter wallet refreshes from `/api/wallet/`.
- [ ] Create the production PostgreSQL database.
- [ ] Back up the existing database before any migration.
- [ ] Set `SECRET_KEY`, `DEBUG=False`, `ALLOWED_HOSTS`,
      `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`,
      `DATABASE_URL`, and `REQUIRE_POSTGRES=True`.
- [ ] Deploy the updated Django application to a paid always-on host.
- [ ] Run approved migrations only after the backup is complete.
- [ ] Configure HTTPS, health checks, logs, static files, and secrets.
- [ ] Configure Firebase credentials on the backend host.
- [ ] Verify the Firebase ID-token authentication flow over HTTPS.
- [ ] Run Android/iOS builds and test registration and role routing.
- [ ] Set `BONDLY_API_URL` to a reachable backend URL when building for a device.
      The default API URL is a placeholder; use HTTPS for device testing.
- [ ] Enable Windows Developer Mode if Flutter reports that plugin symlink
      support is unavailable, then rerun `flutter pub get`.
- [ ] Run a mobile Razorpay checkout test in sandbox.
- [ ] Run a real Agora call test and configure production call evidence.
- [ ] Verify speaker approval only through Django staff/admin.
- [ ] Review and approve KYC requests through Django admin.
- [ ] Confirm withdrawal bank details and payout provider operations.
- [x] Repaired the local Android NDK
      `C:\Users\Dell\AppData\Local\Android\sdk\ndk\27.0.12077973` through
      SDK Manager; the debug APK now builds. See
      `BONDLY_ANDROID_BUILD_REPORT.md`.
- [ ] Perform no deployment or migration action until explicitly approved.
