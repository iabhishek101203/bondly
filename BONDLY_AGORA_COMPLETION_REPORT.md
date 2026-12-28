# Bondly Agora Call Completion Report

## Official documentation reviewed

- Agora token authentication and server-side token generation:
  https://docs.agora.io/en/realtime-media/rtc/build/authenticate-users/deploy-token-server
- Agora channel event notifications and signatures:
  https://docs.agora.io/en/api-reference/api-ref/rtc/channel-event-types
- Agora RTC billing policy:
  https://docs.agora.io/en/realtime-media/rtc/reference/billing-policies

## Implementation completed

- Removed development stub Agora tokens. Agora tokens now require
  `AGORA_APP_ID` and `AGORA_APP_CERTIFICATE` in every environment.
- Added Agora Notifications callback:
  `POST /api/calls/agora-notifications/`
- Verifies raw request bodies using:
  - `Agora-Signature-V2` with HMAC-SHA256
  - `Agora-Signature` with HMAC-SHA1 fallback
- Rejects callbacks when `AGORA_CUSTOMER_SECRET` is missing or the signature is invalid.
- Added `noticeId` replay protection through a unique event ledger.
- Processes communication profile join events `107` and leave events `108`.
- Tracks separate caller/callee join timestamps.
- Only sets `connected_at` and active status after both participants have signed
  Agora join events.
- Changed `/join/` and `/connect/` so neither endpoint marks a call connected.
- `/connect/` remains as a read-only compatibility status endpoint.
- Uses server/Agora event timestamps for connection and duration calculation.
- Rejects client duration and token fields from call end requests.
- Made end-call and leave-event settlement idempotent.
- Handles missed, rejected, abandoned, failed, duplicate end, and insufficient
  balance outcomes.
- Added signed Agora event audit records and a migration.
- Added Flutter Agora token renewal handling.

## What works locally

- Agora credential fail-close behavior.
- Participant-scoped Django Agora token API.
- Unsigned notification rejection.
- HMAC-SHA256 notification acceptance.
- Replay/duplicate notification handling.
- Both-participant join evidence.
- Leave-event call completion and server duration.
- Missed/rejected/abandoned/failed end states.
- Idempotent duplicate end-call behavior.
- Existing call history API.

## Automated test results

- Full Django suite: 127 passed, 1 skipped.
- Agora call suite: 23 tests passed after final additions.
- Flutter static analysis: no issues.
- Flutter tests: 31 passed.
- Django system check passed.
- Migration consistency check found no missing migrations.

The local migration was not applied to the existing database.

## Real integrations not tested

- No Agora project credentials were available.
- No Agora Console callback was configured.
- No real Agora callback reached Django.
- No real two-device call was placed.
- No real mobile APK/IPA build was run.

## Agora dashboard actions required

1. Enable Agora RTC token authentication and obtain the App Certificate.
2. Enable Agora Notifications for the RTC project.
3. Configure the HTTPS callback URL.
4. Record the callback Customer Secret.
5. Set:
   - `AGORA_APP_ID`
   - `AGORA_APP_CERTIFICATE`
   - `AGORA_CUSTOMER_SECRET`
   - optionally `AGORA_CUSTOMER_KEY`
6. Send test join/leave notifications and verify `/api/calls/recent/`.
7. Perform a real two-device call and verify both join events and leave event.

## Billing safety decision

Call billing remains disabled by default:

`CALL_BILLING_ENABLED=False`

Billing must remain false until:

- Agora Notifications are enabled and receiving real callbacks.
- Callback signatures are verified in the production HTTPS deployment.
- Two signed join events establish `connected_at`.
- Signed leave events establish server duration and settlement.
- A real two-device call passes end-to-end and replay/idempotency tests.

If these conditions are not all met, safe to enable is **No**.
