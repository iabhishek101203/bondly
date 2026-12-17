# Bondly — Render + Neon Deployment Plan (Phase 3A, ₹0 dev/testing)

- Date: 2026-12-16 · Mode: preparation only. Nothing was deployed; no Render, Neon, AWS, or Oracle resource was created; no migration ran against any remote or existing database; no financial data was touched; nothing was committed or pushed; no Flutter UI changed; no paid service introduced. The only file created is this report — every proposed code/config change below is **pending your approval** and none has been applied.

## 1. Current deployment readiness

Re-verified against the live tree, not prior reports:

- **Migrations**: `python manage.py makemigrations --check --dry-run` → "No changes detected" (exit 0); `manage.py check` clean. All seven apps carry `migrations/0001_initial.py` with correct dependency ordering (`users` first; `wallet` after `users` + auth; `payments`/`kyc`/`rooms`/`calls` after `users`; `withdrawals` after `users` and `wallet`) and all ledger-critical constraints inside them (unique operation-entry, non-negative balance checks, idempotency uniques, partial uniques for payments/rooms). A fresh PostgreSQL database can therefore be initialized with `migrate` alone — previously proven on fresh SQLite test databases and now structurally confirmed for Postgres-compatible DDL.
- **Dependencies**: `requirements.txt` pins Django 4.2.16, DRF 3.15.2, `psycopg2-binary`, `firebase-admin`, `razorpay`, `gunicorn`, `whitenoise`, `agora-token-builder` — all wheel-installable, no native toolchain needed on Render's builder.
- **Python compatibility**: local interpreter is 3.13.7 while Django 4.2 supports up to 3.12; the plan pins **Python 3.12.x** on Render (`PYTHON_VERSION`). Django 4.2 LTS support ends April 2026 — track a 5.2 upgrade separately.
- **Static files**: WhiteNoise with `CompressedManifestStaticFilesStorage` is already configured; a build-time `collectstatic` is sufficient (no Nginx needed). Media storage is unused by current code.
- **Health endpoint**: `/health/` (and `/`) returns a JSON 200 — suitable as Render's `healthCheckPath`.
- **Auth/API**: DRF Firebase bearer authentication (`apps.users.authentication.FirebaseAuthentication`) and every `/api/...` route verified present in `bondly_backend/urls.py`; the only non-authenticated routes are the health check and the HMAC-verified Razorpay webhook — correct posture for a public host.
- **Gunicorn**: `gunicorn.conf.py` exists but derives workers from CPU count (3 workers on a 0.1-CPU free instance is wasteful) and binds port 8000 — Render requires binding `$PORT`. The recommended command below bypasses that file.
- **`manage.py check --deploy`** reports six warnings today, all environmental/production-posture (insecure default `SECRET_KEY`, `DEBUG=True` default, unset HSTS/SSL-redirect/secure session/CSRF cookies). They resolve via the env matrix and the settings additions proposed in §2 — none is a code defect.
- **One real blocker found** (see Blocker B1): the `DATABASE_URL` parser in `bondly_backend/settings.py` mishandles Neon connection strings — demonstrated offline with dummy values (no database contacted): a URL ending `.../neondb?sslmode=require` parses the database name as `neondb?sslmode=require`, percent-encoded passwords (e.g. `%40`) are passed through un-decoded, and `sslmode` is dropped entirely (connection relies on libpq `prefer` rather than `require`). Deployment must not proceed until this settings change is approved.

## 2. Required configuration (proposed, approval-gated)

All items below modify exactly one file, `bondly_backend/settings.py`, plus optionally `requirements.txt`. Nothing is hardcoded — hosts, keys, and origins arrive via environment variables.

1. **B1 — Replace the hand-rolled `DATABASE_URL` regex** with stdlib parsing: `urllib.parse.urlsplit` + `unquote` for user/password, honoring an explicit port, merging query params, and forcing `sslmode=require` for any `postgres://` URL (Neon requires TLS). Zero new dependencies. Without this, Neon URLs either fail outright (query-string pollution) or silently downgrade TLS posture.
2. **Fail-fast guard against ephemeral SQLite**: when the Render-injected `RENDER` env var is set (or generally when `DEBUG=False`) and `DATABASE_URL` is missing or not a PostgreSQL URL, raise `ImproperlyConfigured` at startup instead of falling back to SQLite on ephemeral disk. Rationale: the wallet ledger must never silently land on a filesystem that Render deletes on each deploy. SQLite remains available only for local/tests with `DEBUG=True`.
3. **Production security posture (active only when `DEBUG=False`)**: `SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')` (Render terminates TLS), `SECURE_SSL_REDIRECT = True`, `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`, `SECURE_REFERRER_POLICY = 'same-origin'`, `SECURE_HSTS_SECONDS = 300` initially (raise after burn-in; HSTS is deliberately conservative because it is sticky for browsers).
4. **`CSRF_TRUSTED_ORIGINS` from the environment**: new `CSRF_TRUSTED_ORIGINS` variable (comma-separated absolute origins, e.g. `https://<service>.onrender.com`) replacing the current static `http://`-only list derived from `ALLOWED_HOSTS`, so Django admin POSTs work over HTTPS.
5. **`SECRET_KEY`/`DEBUG` discipline**: no code change needed — the plan mandates `DEBUG=False` and a ≥50-char generated `SECRET_KEY` via env (satisfying deploy-check W009/W018); defaults remain dev-friendly for local runs.
6. **Logging**: gate the `apps` logger level with a `LOG_LEVEL` env (default `INFO`; `DEBUG` locally). Render captures stdout/stderr; keep Gunicorn access logs on stdout.
7. **Optional `render.yaml`** (Render Blueprint, contents in §3) — pure additive IaC for reproducible service creation; approving it does not create anything by itself.

## 3. Exact Render build and start commands

- **Root Directory** (Render dashboard field): `bondly_backend`
- **Runtime**: environment variable `PYTHON_VERSION=3.12.7` (native Python environment; Render reads it from the repo root or service env)
- **Build command**:
  `pip install --upgrade pip && pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput`
  (migrate here targets the **fresh** Neon database only — see §6 before ever reusing it against a populated DB)
- **Start command**:
  `gunicorn bondly_backend.wsgi:application --workers 2 --threads 4 --timeout 60 --access-logfile - bondly_backend.wsgi:application` — concretely: `gunicorn bondly_backend.wsgi:application -w 2 --threads 4 --timeout 60 --bind 0.0.0.0:$PORT --access-logfile - --error-logfile -` (ignores the CPU-count-based `gunicorn.conf.py`, which is EC2-shaped)
- **Health check path**: `/health/`
- **Instance type**: Free (750 hours/month shared, 512 MB / 0.1 CPU)
- **Proposed `render.yaml`** (repo root, pending approval):
  ```yaml
  services:
    - type: web
      name: bondly-backend
      runtime: python
      rootDir: bondly_backend
      buildCommand: pip install --upgrade pip && pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput
      startCommand: gunicorn bondly_backend.wsgi:application -w 2 --threads 4 --timeout 60 --bind 0.0.0.0:$PORT --access-logfile - --error-logfile -
      healthCheckPath: /health/
      plan: free
      envVars:
        - key: PYTHON_VERSION
          value: 3.12.7
        - key: DEBUG
          value: "False"
        - key: DATABASE_URL
          sync: false   # paste the Neon connection string in the dashboard
        - key: SECRET_KEY
          sync: false
        - key: ALLOWED_HOSTS
          sync: false
        - key: CSRF_TRUSTED_ORIGINS
          sync: false
        - key: FIREBASE_PROJECT_ID
          sync: false
        - key: FIREBASE_PRIVATE_KEY_ID
          sync: false
        - key: FIREBASE_PRIVATE_KEY
          sync: false
        - key: FIREBASE_CLIENT_EMAIL
          sync: false
        - key: FIREBASE_CLIENT_ID
          sync: false
        - key: FIREBASE_CLIENT_CERT_URL
          sync: false
        - key: RAZORPAY_KEY_ID
          sync: false
        - key: RAZORPAY_KEY_SECRET
          sync: false
        - key: RAZORPAY_WEBHOOK_SECRET
          sync: false
        - key: CORS_ALLOWED_ORIGINS
          sync: false
        - key: WALLET_SIGNUP_BONUS_FROM
          sync: false
        - key: WALLET_SIGNUP_BONUS_TOKENS
          value: "50"
        - key: AGORA_APP_ID
          sync: false
        - key: AGORA_APP_CERTIFICATE
          sync: false
  ```

## 4. Required environment variables (names only)

`SECRET_KEY` · `DEBUG` (set `False`) · `ALLOWED_HOSTS` (`<service>.onrender.com`) · `DATABASE_URL` (Neon PostgreSQL URL) · `PYTHON_VERSION` · `CSRF_TRUSTED_ORIGINS` (new, after approval) · `LOG_LEVEL` (optional) · Firebase Admin: `FIREBASE_PROJECT_ID` and either `FIREBASE_CREDENTIALS_PATH` (not usable on Render's ephemeral disk — prefer the individual vars) or `FIREBASE_PRIVATE_KEY_ID`, `FIREBASE_PRIVATE_KEY`, `FIREBASE_CLIENT_EMAIL`, `FIREBASE_CLIENT_ID`, `FIREBASE_CLIENT_CERT_URL` · Razorpay: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` (test keys; leave webhook secret unset to keep `/api/payments/webhook/` failing closed with 503 rather than accepting unauthenticated callbacks) · Agora: `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE` (optional; unset ⇒ the agora-token endpoint returns 503 and everything else works) · wallet activation: `WALLET_SIGNUP_BONUS_FROM` (decide explicitly; unset keeps every new wallet `pending_review`, locking gifts/rewards/withdrawals — set it to the deployment timestamp when you want the bonus active) and `WALLET_SIGNUP_BONUS_TOKENS` · `CORS_ALLOWED_ORIGINS` (Flutter-web origins only; native Android/iOS apps are unaffected by CORS). Render injects `PORT` and `RENDER` automatically. No secret values appear anywhere in this report; nothing was logged.

## 5. Neon database setup instructions (to execute only after approval)

1. Create the free Neon project (no card required today); copy the **pooled** connection string for the dev environment (Neon's pooling is desirable for a two-worker Gunicorn under the free compute-hour allowance).
2. Store the URL as the Render secret `DATABASE_URL`. After Blocker B1's fix, any of Neon's URL shapes work; until then, as an interim-only workaround, strip the `?sslmode=require` query and URL-encode any special characters in the password, and prefer a password without reserved characters — but the proper path is approving B1.
3. SSL: Neon requires TLS; post-B1 settings enforce `sslmode=require` at the driver level rather than trusting URL query params.
4. Migration command (fresh DB only): `python manage.py migrate --noinput` — executed either inside the Render build (as configured) or manually once via a shell before first traffic.
5. Backup/export: Neon free retains data with scale-to-zero compute (~sub-second cold start on first query); schedule logical backups with `pg_dump` against the connection string before any future destructive operation (the Phase 2A report already mandates backups for any migration on populated databases), and keep the project's delete-protection setting on. Neon free storage is ~1 GB per project — ample for the ledger at dev scale.

## 6. Safe migration procedure for a fresh database

1. Confirm `makemigrations --check --dry-run` is clean (re-verified clean today).
2. Point `DATABASE_URL` at the new, empty Neon database; no prior tables exist, so `migrate` applies `users → wallet/payments/kyc/rooms/calls → withdrawals` in dependency order, creating every ledger table with its constraints in DDL.
3. Create the Django superuser interactively once (`python manage.py createsuperuser` via a Render shell) for KYC/withdrawal/payment admin workflows.
4. Decide `WALLET_SIGNUP_BONUS_FROM` before first real signups so wallet activation behaves as intended; reconcile any pre-existing wallet via the admin reconciliation flow if needed.
5. Never run `migrate` against a populated database without a `pg_dump` taken immediately prior; never use `--fake`/`--fake-initial` on this fresh path (that guidance exists only for legacy pre-migration databases, per Phase 2A).

## 7. Flutter connection instructions

- Build/run with `--dart-define=BONDLY_API_URL=https://<service>.onrender.com` (Android, iOS, and web). `lib/services/api_service.dart:21` reads this define; no source edit is required and none was made.
- Hardcode scan of `lib/` found only: that placeholder default plus development comments (`localhost:8000`, `10.0.2.2:8000`), a comment referencing a dead `localhost:5000`, and the DiceBear avatar CDN URL (an intentional external asset, unaffected). **No Flutter deployment blocker exists.** Two non-blocking cautions: builds must always pass the define (the placeholder default fails at runtime if forgotten), and cleartext HTTP is never used once the HTTPS define is supplied.
- First API call after Render's spin-down may take ~1 minute (see §9); Flutter's error paths surface that as a network error rather than silently retrying — acceptable for dev only.

## 8. Security checklist

- Django is sole authority for wallet/earnings/withdrawal mutations; Flutter and Firestore perform none (Firestore rules deny financial fields and gift subdocuments; verified earlier and unchanged).
- Payment integrity: server-side catalog pricing, HMAC-verified verify/webhook paths with captured-status/amount checks, idempotent ledger credit (`payment:<id>` key), webhook failing closed (503) when its secret is unset — preserve the unset webhook secret until a stable always-on host exists.
- Withdrawals: role + KYC gates, atomic reservation, exact-once refunds; KYC data masked (last-4/IFSC/PAN) and never written to Firestore by the app.
- Firebase: ID tokens verified server-side via Admin SDK env vars; use a dedicated service account, least privilege, and rotate the key if the old EC2 host ever stored it.
- Secrets: env-var-only (Render secret store); never in the repo, logs, or this report; `DEBUG=False` closes stack traces; admin secured by a strong superuser password since it is internet-reachable at `https://<service>.onrender.com/admin/`.
- TLS: Render terminates HTTPS; post-approval settings add proxy-header trust, SSL redirect, secure cookies, conservative HSTS, and `sslmode=require` to Postgres.
- The simulated Razorpay success block in `lib/screens/payment_page.dart` remains a stub — it is not wired as any real payment flow, and no change here promotes it to one.

## 9. Free-tier limitations (must be accepted before deploy)

- **Render free spins down after 15 idle minutes** and takes roughly a minute to wake — fine for development, unacceptable for anything production-like. Neon compute scales to zero with ~0.5 s first-query wake. Consequence for money paths: **Razorpay webhooks may hit a cold service**, relying on retry behavior, and daily-reward/wallet calls can see cold-start latency. This stack must be treated as development/testing only — no real financial transactions or production availability, as the assessment also concluded.
- 750 Render compute-hours/month are shared account-wide; only one service is planned.
- No background workers/cron on the free plan; none are currently required.
- Render free disks are ephemeral — hence the Neon-only database mandate and the proposed SQLite fail-fast guard.
- Neon free has no SLA; keep `pg_dump` exports as the backup story.

## 10. Remaining blockers and estimated costs

- **Blocker B1 (must fix before deploy)**: `settings.py` `DATABASE_URL` parser breaks Neon URLs (query-string leaks into the DB name; percent-encoded passwords undecoded; sslmode dropped). Fix is stdlib-only; awaiting your approval to apply the §2 change set.
- Approval-gated hardening: production security settings (proxy header, SSL redirect, secure cookies, HSTS), env-driven `CSRF_TRUSTED_ORIGINS`, SQLite fail-fast guard, `LOG_LEVEL` gating, and the optional `render.yaml`.
- Operational prerequisites: generate `SECRET_KEY`; provision Firebase Admin env vars; Razorpay test keys (webhook secret left unset); explicit `WALLET_SIGNUP_BONUS_FROM` decision; create the superuser after first deploy.
- Carry-over items unchanged from prior phases: two pre-existing calls-app test failures (test-side), role self-assignment window, KYC blank-bank validation, Razorpay SDK stub, call billing absence — none blocks this deployment but all remain open for Phase 2B/2C.
- **Estimated cost: ₹0** as specified (Render free + Neon free). Future upgrades for the stable-demo tier: Oracle Always Free VM or Fly Free-plan always-on machine at ₹0-within-allowance; Render Starter ≈ ₹630/month when paid availability is wanted.

Stop point: report delivered; no deployment actions taken. Awaiting your approval — minimum: the §2 settings change set (B1 mandatory, the security block recommended) — before any code, blueprint file, or cloud resource is created.
