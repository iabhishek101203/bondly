# Bondly Full-Application Integration Audit

## Validation summary

- Django system check: passed.
- Django migration check: no missing migrations.
- Django full suite: 135 passed, 1 skipped.
- Payment API suite: 22 passed.
- Room/payment targeted suite: 33 passed.
- Flutter dependency resolution: passed.
- Flutter analysis: no issues.
- Flutter test suite: 31 passed.
- Android debug build: attempted, blocked by a malformed local Android NDK
  `27.0.12077973` missing `source.properties`.
- No database migration was applied.

## Feature matrix

| Feature | Flutter surface | API/service | Django endpoint | Status |
|---|---|---|---|---|
| Listener registration | `user_registration_screen.dart` | Firebase Auth + `updateMe` | `PUT /api/users/me/` | Working and tested locally |
| Sign in | `SignInScreen` | Firebase Auth | Firebase sign-in; `/api/users/me/` routing | Implemented, external sign-in unverified |
| Speaker application | registration/speaker flows | `requestSpeakerAccess` | `POST /api/users/me/speaker-request/` | Working and tested |
| Speaker approval | Django admin | Staff admin action | Django model/admin | Working locally |
| Listener profile | listener profile screen | wallet/reward/`updateMe` | `/api/wallet/`, `/api/users/rewards/daily/status/`, `/api/users/me/` | Implemented; profile editing fixed |
| Speaker profile | speaker profile screen | wallet/KYC/`updateMe` | `/api/wallet/`, `/api/kyc/status/`, `/api/users/me/` | Implemented; profile editing fixed |
| Speaker discovery | listener home/connect | Firestore streams | Firestore | Implemented; external data unverified |
| Favourites | listener profile/home/connect | Firestore favorites | Firestore | Implemented; real Firebase unverified |
| Live rooms | listener live room | Firestore room streams | `GET /api/rooms/` | Implemented; external sync unverified |
| Go Live | Go Live screen | Firestore + `createRoom/endRoom` | `POST/GET/POST /api/rooms/` | Implemented and backend permissions tested |
| Room join/leave | live room screen | Firestore counters | Django audit | Implemented; real sync unverified |
| Room sync security | Django room API | N/A | `/api/rooms/<id>/sync/`, `/end/` | Fixed: host-only sync; client gift/earnings ignored |
| Gifts | gift panel | `sendGift` | `POST /api/wallet/gifts/` | Working and tested locally |
| Wallet | listener/speaker screens | `getWallet`, `getWalletTransactions` | `/api/wallet/` | Working and tested |
| Daily rewards | listener home/profile | reward status/claim | `/api/users/rewards/daily/*` | Working and tested |
| KYC | speaker KYC screen | `submitKyc`, `getKycStatus` | `/api/kyc/*` | Implemented and tested |
| Earnings | speaker earnings screen | wallet/transactions | `/api/wallet/transactions/` | Implemented and tested |
| Withdrawals | earnings screen | withdrawal request/history | `/api/withdrawals/*` | Implemented and tested |
| Call history | recents/listener recents | `getRecentCalls` + Firestore history | `/api/calls/recent/` | Implemented; real calling unverified |
| Agora calls | call screen | token/join/end | `/api/calls/*` | Implemented; real callback/two-device testing pending |
| Razorpay | payment page | order/verify/cancel | `/api/payments/*` | Implemented; sandbox transaction pending |
| Notifications | profile/navigation | No dedicated backend/UI | None | Partially implemented/incomplete |
| Privacy | profile/navigation | No privacy screen | None | Incomplete |
| Help/support | profile/navigation | No support destination | None | Incomplete |
| Logout | listener/speaker profiles | Firebase `signOut` | Not required | Working locally |

## Navigation audit

- Landing routes to account creation and sign-in correctly.
- Sign-in is defined in `user_registration_screen.dart` and exported through
  that file's class.
- Listener and speaker profiles route to logout and landing correctly.
- Listener profile routes to Add Tokens and refreshes the wallet on return.
- Speaker profile routes to KYC and earnings.
- Speaker Dashboard routes to Go Live and earnings.
- No route references the deleted generic `profile_screen.dart`.
- `lib/screens/user_profile.dart` is empty and unreferenced.
- Notifications, privacy and support have no complete destinations.

## Contract fixes

- Removed the duplicate Razorpay cancel URL registration.
- Restricted room sync to the room host.
- Room end/sync now ignore client-supplied gift and earnings totals.
- Added profile-name editing in both role-specific profile screens.
- Restored call and speaker API methods in the Flutter API service.
- Firestore remains for real-time rooms, favorites, chat and call log UI.
- Wallet, gift, payment and withdrawal balances remain Django-authoritative.

## Financial safety

- `CALL_BILLING_ENABLED=False` remains unchanged.
- Flutter cannot set call duration or billing tokens.
- Flutter cannot set room gift/earnings totals.
- Payment amount and token quantity are server catalog values.
- Gifts, rewards, withdrawals and call operations use idempotent ledger paths.

## Remaining blockers

- Firebase project credentials and real authentication.
- Razorpay test credentials and a real sandbox checkout.
- Agora credentials, callback configuration and two-device test.
- Android NDK repair.
- Notifications backend/feed.
- Privacy and support destinations.

## Android build

```powershell
cd C:\Users\Dell\bondly
flutter clean
flutter pub get
flutter build apk --debug
```

Repair/reinstall Android NDK 27 before retrying. No repository migration or
database operation is required for this build.
