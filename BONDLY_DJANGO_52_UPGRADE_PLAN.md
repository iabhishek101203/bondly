# Bondly — Django 5.2 LTS Upgrade Compatibility Assessment (Phase 3B)

- Date: 2026-12-16 · Mode: READ-ONLY. No source file, requirement, migration, database, deployment, cloud resource, or Git state was modified. The only file created is this report. No upgrade was performed; every recommended change below awaits approval.
- Baseline verified today: Django 4.2.16, Python 3.12 target (3.13.7 locally), `makemigrations --check --dry-run` clean, `manage.py check` clean, all seven apps' `0001_initial` migrations intact and unapplied to any remote database.

## 1. Dependency compatibility table

Verified against installed metadata, the package index visible to this environment, and current upstream support statements (sources cited at the end). Django 5.2 supports Python 3.10–3.14, so the Python 3.12 target is squarely supported.

| Package (current pin) | Django 5.2 + Python 3.12 status | Verdict |
|---|---|---|
| `Django==4.2.16` | 4.2 extended support ended April 2026; 5.2 LTS is supported into 2028 | **Upgrade to `Django==5.2.20`** — latest 5.2 patch visible in the index (5.2.1→5.2.20 series) |
| `djangorestframework==3.15.2` | 3.15.x predates Django 5.2 support; DRF officially supports only latest patches per series | **Upgrade to `3.16.1`** (first stable line with declared Django 5.1/5.2 + Python 3.13 support, per the 3.16 announcement); 3.17/3.18 also declare 5.2 support and are an optional later bump if you prefer newest |
| `django-cors-headers==4.4.0` | 4.4.0 predates Django 5.2; the changelog adds Django 5.2 support in 4.7.0 and Django 6.0 in 4.9.0 (4.2–6.0 range supported) | **Upgrade to `4.9.0`** — covers both the current 4.2 baseline during transition and 5.2 afterward |
| `psycopg2-binary==2.9.9` | Django 5.2 still runs the psycopg2 backend path (psycopg 3 is the recommended driver; psycopg2 remains usable today, with removal signaled for a future release) | **Keep psycopg2 for this upgrade; bump pin to `2.9.13`** (latest patch, Python 3.12 wheels, bug/security maintenance). Plan a psycopg 3 (`psycopg[binary]`) migration before Django 6.0 |
| `gunicorn==22.0.0` | WSGI-server-agnostic; runs under any Django | Keep pinned; optional low-risk bump to 23.0.0+ for upstream fixes (26.x/27.x now exist) — not required for 5.2 |
| `whitenoise==6.7.0` | Framework-agnostic middleware + storage backend; works with Django 5.x when wired through `STORAGES` | Keep 6.7.0; optional bump to 6.12.0 at the same time. The mandatory change is the settings wiring (see §3), not the package |
| `python-dotenv==1.0.1` | Django-independent | Keep |
| `firebase-admin==6.5.0` | Django-independent; Python 3.12 compatible | Keep |
| `razorpay==1.4.2` | HTTP client SDK; Django-independent | Keep |
| `agora-token-builder==1.0.0` | Pure-Python token builder; Django-independent | Keep |
| `Pillow==10.4.0` | **No `ImageField`, no `PIL` import anywhere in `apps/` or project code** (grep-verified) | Candidate for **removal** from `requirements.txt` — unused weight and an unnecessary CVE surface; removal is behavior-neutral |

No lockfiles exist (`requirements.txt` is the sole dependency manifest — verified), so there is no secondary pin set to reconcile.

## 2. Required package version changes

`bondly_backend/requirements.txt`, exactly:

- `Django==4.2.16` → `Django==5.2.20`
- `djangorestframework==3.15.2` → `djangorestframework==3.16.1`
- `django-cors-headers==4.4.0` → `django-cors-headers==4.9.0`
- `psycopg2-binary==2.9.9` → `psycopg2-binary==2.9.13`
- Optional in the same pass: `gunicorn==23.0.0`, `whitenoise==6.12.0`, and deletion of `Pillow==10.4.0`.
- Everything else unchanged. No replacement packages are required; nothing else is blindly upgraded.

## 3. Deprecated / removed API findings (grep-verified against the entire backend)

1. **Blocking removal — `STATICFILES_STORAGE`** (`bondly_backend/settings.py:125`). The setting was deprecated in Django 4.2 and is removed/ignored from Django 5.1 onward, so under 5.2 WhiteNoise's manifest storage would be silently inactive and static files (including Django admin assets) would serve uncompressed, unhashed. Required replacement in `settings.py`:
   ```python
   STORAGES = {
       "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
       "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
   }
   ```
   This is the only mandatory source change for the upgrade.
2. **Deprecation warning, not a 5.2 break — `CheckConstraint(check=…)`** (`apps/wallet/models.py:87,91,95`, and the serialized form inside `apps/wallet/migrations/0001_initial.py:93-101`). Django 5.1 introduced `condition=` and deprecates `check=` with removal slated for Django 6.0; on 5.2 this emits `RemovedInDjango60Warning` only, and the historical migration files remain loadable through the shim. Recommended handling: **leave models and migrations untouched for this upgrade**, accept the warnings, and modernize the kwarg in a dedicated, pre-6.0 pass. Reason for deferral: converting the wallet check constraints to `condition=` can make the autodetector emit constraint re-create operations (remove+add), which on PostgreSQL would briefly drop the ledger's non-negativity constraints mid-deploy — a change that deserves its own maintenance-window plan rather than a ride-along.
3. **Deprecation posture, unchanged behavior — `unique_together`** (`apps/users/models.py:114` and `apps/users/migrations/0001_initial.py:52`). Still honored by Django 5.2; the modern `UniqueConstraint(fields=('user','reward_date'), name=…)` swap is optional and would add a state migration, so defer alongside item 2. Daily-reward duplicate protection is unaffected by the warning.
4. **Modern and already 5.x-ready**: `UniqueConstraint(condition=~Q(...))` in `apps/payments/models.py:72` and `apps/rooms/models.py:60` already uses the current `condition=` API; `PositiveBigIntegerField`, `JSONField(default=dict)`, `models.CheckConstraint` names, `path()/include()` URLconf, string middleware paths (WhiteNoise/CORS placements), `select_for_update()` with `transaction.atomic()`, `timezone.localdate()/make_aware()`, and `auto_now/auto_now_add` semantics are all stable across 4.2→5.2.
5. **Not present anywhere** (grep-verified, so no action needed): `pytz` usage, `ugettext*`, `force_text`/`smart_text`, `index_together`, `USE_L10N`, `providing_args`, signals/receivers, custom management commands, `ImageField`/`PIL` imports, `get_storage_class`, `default_app_config`. The custom `BondlyUser` is not `AUTH_USER_MODEL`, so Django 5.x auth-surface changes do not touch it; DRF's `BaseAuthentication`/permission-decorator APIs used here are unchanged in 3.16.
6. **DRF 3.16 behavior deltas**: the release notes call out `UniqueConstraint`-aware serializer validation changes. Bondly's serializers are hand-written `Serializer` classes (gift/withdrawal/payment/KYC payloads) and read-only `ModelSerializer`s, none of which expose model-level unique constraints as serializer validators, so no behavioral impact is expected; the post-upgrade test matrix in §6 is the guard.

## 4. Migration compatibility assessment

- Operations used across the seven `0001_initial` files: `CreateModel` (with `db_table`, FKs incl. `PROTECT`/`SET_NULL`/`CASCADE`, `OneToOneField`, `PositiveBigIntegerField`, `JSONField`), `AddConstraint` with `UniqueConstraint(fields=…)` and `UniqueConstraint(condition=~Q(…))`, `CheckConstraint(check=Q(…))` (legacy kwarg), `unique_together`, and `swappable_dependency(AUTH_USER_MODEL)` in `wallet`. Every one of these constructs is loadable by Django 5.2's migration loader — the `check=` shim specifically remains functional until 6.0 — so the existing files load and plan without regeneration.
- Dependency graph (`users` → `wallet`/`payments`/`kyc`/`rooms`/`calls`; `withdrawals` after `users`+`wallet`; auth/swappable dependency in `wallet`) is version-independent.
- **No migration file is regenerated, edited, or deleted by this upgrade.** The post-upgrade gate is: `python manage.py makemigrations --check --dry-run` must still report "No changes detected". If Django 5.2's autodetector instead proposes a diff (most plausibly from the `check=` → `condition=` serialization drift), **stop and report the proposed operations before committing anything** — that outcome feeds the deferred modernization pass in §3.2/§3.3, exactly as the restriction against weakening or rewriting financial schema requires.
- No database — local `db.sqlite3`, Neon, or otherwise — has migrations applied by this phase; the fresh-Neon procedure from the Render/Neon plan remains the only sanctioned migration target, now executed under 5.2.

## 5. Security implications

- The primary security driver stands: Django 4.2 left extended support in April 2026, so the ledger-handling backend currently runs an unpatched framework; moving onto the 5.2 LTS patch stream (5.2.20) restores timely security maintenance through the LTS window.
- Secondary exposure reductions: DRF 3.16+ and django-cors-headers 4.9.0 pick up their respective fix streams; `psycopg2-binary` 2.9.13 carries the latest driver maintenance; dropping the unused Pillow pin removes an unnecessary image-parsing CVE surface entirely.
- Integrity-preserving specifics: the `STORAGES` rewrite keeps WhiteNoise manifest hashing active (admin/static asset integrity survives the upgrade); the wallet's non-negative check constraints, idempotency uniques, and partial uniques are untouched in schema and enforcement; Razorpay HMAC verification and webhook fail-closed behavior depend only on settings/env values, not Django internals, and are unaffected.
- Expect the same six `check --deploy` environment warnings before and after (secret key length via env, DEBUG posture, HSTS/SSL/secure-cookie toggles) — those belong to the already-approved-pending Phase 3A settings block, not this upgrade. No security setting is weakened here and no secret is introduced or echoed anywhere in this report.

## 6. Exact files that need modification

1. `bondly_backend/requirements.txt` — the version changes in §2 (plus optional gunicorn/whitenoise bumps and Pillow removal).
2. `bondly_backend/bondly_backend/settings.py` — replace the `STATICFILES_STORAGE` line with the `STORAGES` mapping in §3.1.

That is the complete mandatory-change surface. Optional/deferred (not part of this upgrade): `apps/wallet/models.py` constraint-kwarg modernization, `apps/users/models.py` `unique_together` → `UniqueConstraint` swap, both paired with their own migration-planning pass ahead of Django 6.0.

## 7. Test plan (executed post-approval, expectations stated now; nothing weakened or hidden)

Pre-upgrade baseline (already recorded this session): five-app suite 62 OK/1 SQLite skip; rooms 7/7; calls 6/8 with the two known pre-existing test-side Agora failures; Flutter 28/28.

Post-upgrade sequence, with the assertions and expectations pinned before running:

1. `pip install -r requirements.txt` (upgraded pins only), then `python manage.py check` and `python manage.py check --deploy` — expect zero errors and the identical six environment warnings.
2. `python manage.py makemigrations --check --dry-run` — expect "No changes detected"; any proposed diff halts the upgrade for review (§4).
3. `python manage.py collectstatic --noinput` — expect success and hashed files under `staticfiles/`, proving the `STORAGES` wiring kept manifest storage active.
4. `python manage.py test apps.users apps.wallet apps.payments apps.withdrawals apps.kyc apps.rooms apps.calls -v 2` — expectations: users/wallet/payments/withdrawals/kyc/rooms suites green with unchanged assertions (ledger amounts, idempotency counts, reservation/refund math, KYC gates, reward streak/bonus/duplicate cases); calls suite keeps exactly its two pre-existing failures (patch-target and DEBUG-gated stub-token issues, documented in Phase 2) and gains no new ones; the wallet concurrency overspend test remains skipped on SQLite.
5. Optional PostgreSQL parity run (local container or CI) — primarily to un-skip `test_concurrent_gifts_cannot_overspend` under real `SELECT FOR UPDATE` and to confirm identical partial-unique/check-constraint DDL; also a deliberate smoke for the fresh-Neon path. Remote/production databases are never touched.
6. Optional warning hygiene: run tests once with `-Wd` to inventory `RemovedInDjango60Warning` occurrences; the expected inventory is the three wallet `CheckConstraint` sites (and any framework-internal equivalents) — recorded, not silenced, feeding the 6.0-prep backlog.

Failure triage policy: any new red test is classified as version-induced, dependency-induced, Postgres-specific, or a pre-existing application bug, and reported as such — assertions are never relaxed to reach green.

## 8. Risks and rollback strategy

- **Risk: static-serving regression** if `STORAGES` is mistyped (silent fallback to plain storage). Mitigation: step 7.3's hashed-manifest assertion.
- **Risk: spurious autodetected constraint migrations** from kwarg serialization drift. Mitigation: hard `--check` gate plus the stop-and-report rule in §4; deferred kwarg modernization keeps ledger constraints continuously enforced.
- **Risk: DRF minor-version behavior change** beyond the audited surface. Mitigation: choose the earliest 5.2-capable line (3.16.1) rather than newest, and rely on the unchanged test expectations across all API suites.
- **Risk: psycopg2 path divergence under 5.2** (psycopg 3 preferred upstream). Mitigation: pinned psycopg2 2.9.13 today; scheduled psycopg 3 migration before Django 6.0; Postgres parity run to catch driver-specific issues.
- **Rollback**: the entire change set is two files (`requirements.txt`, `settings.py`); restoring both from the pre-upgrade working-tree state plus `pip install -r requirements.txt` re-lands 4.2.16 exactly. No database schema, migration file, or remote resource changes as part of this upgrade, so rollback has no data implications; the Phase 3A Render/Neon plan remains valid on either framework version.

Sources: [DRF 3.16 announcement (Django 5.1/5.2 + Python 3.13 support)](https://www.django-rest-framework.org/community/3.16-announcement/), [DRF release-notes policy page](https://www.django-rest-framework.org/community/release-notes/), [django-cors-headers changelog (4.7.0 adds Django 5.2; 4.9.0 adds Django 6.0)](https://github.com/adamchainz/django-cors-headers/blob/main/CHANGELOG.rst), [Django 5.2 release notes / supported Pythons](https://github.com/django/django/blob/main/docs/releases/5.2.txt), [Django deprecation timeline (6.0 removals incl. BaseConstraint positional args)](https://docs.djangoproject.com/en/5.1/internals/deprecation/), [Django forum: CheckConstraint check vs condition across 4.2/5.1/6.0](https://forum.djangoproject.com/t/reusable-library-and-incompatible-django-core-changes/40097), [RemovedInDjango60Warning example for CheckConstraint.check](https://github.com/bcgov/cas-registration/issues/3761), [STATICFILES_STORAGE deprecated 4.2 / removed 5.1 guidance](https://docs.appliku.com/docs/how-to-django-static-files/), [django-tenants issue confirming 5.1 ignores STATICFILES_STORAGE](https://github.com/django-tenants/django-tenants/issues/1173), [Django forum: psycopg2 support under Django 5.2](https://forum.djangoproject.com/t/is-psycopg2-still-supported-in-django-5-2/41032), [Django ticket 37033 on psycopg2 deprecation posture](http://code.djangoproject.com/ticket/37033?cnum_hist=2&cversion=1). Package version availability (5.2.20, DRF 3.16.1+, cors-headers 4.9.0, psycopg2-binary 2.9.13, whitenoise 6.12.0, gunicorn 27.x) was enumerated from the package index this environment resolves against. Provider/dependency facts above are paraphrased for licensing compliance.

Stop point: assessment delivered; no dependency, source, migration, or deployment change has been made. Awaiting your approval to apply §2 and §3.1 exactly, followed by the §7 test sequence.

---

# Execution record — approved upgrade applied (2026-12-16)

Applied exactly the mandatory set; optional items (gunicorn/whitenoise bumps, Pillow removal) remain deferred pending a separate go-ahead.

Files changed: `bondly_backend/requirements.txt` (Django==5.2.20, djangorestframework==3.16.1, django-cors-headers==4.9.0, psycopg2-binary==2.9.13; all other pins untouched) and `bondly_backend/bondly_backend/settings.py` (`STATICFILES_STORAGE` replaced by the `STORAGES` mapping with WhiteNoise's compressed-manifest backend under `staticfiles`). No migration file, model, view, serializer, service, test, or database was touched; nothing committed/pushed/deployed.

Verification executed under the upgraded environment:

1. `pip install -r requirements.txt` → Django 5.2.20, DRF 3.16.1, cors-headers 4.9.0, psycopg2-binary 2.9.13 confirmed importable at those versions.
2. `python manage.py check` → exit 0, no issues.
3. `python manage.py makemigrations --check --dry-run` → "No changes detected" — the critical gate proving Django 5.2's autodetector sees zero drift against the untouched seven `0001_initial` migrations, including the legacy-`check=` wallet constraints.
4. `python manage.py check --deploy` → exit 0 with exactly the same six pre-existing environment warnings as on 4.2 (HSTS/SSL-redirect/SECRET_KEY-length/secure session & CSRF cookies/DEBUG) — no new warnings, none cleared here by design (they belong to the Phase 3A settings block).
5. `python manage.py collectstatic --noinput` → 163 files copied, 469 post-processed; hashed manifest filenames confirmed on disk (e.g. `base.96c479cedf7a.css`), proving the `STORAGES` rewrite kept WhiteNoise compressed-manifest storage active rather than silently falling back.
6. Full matrix `python -Wd manage.py test apps.users apps.wallet apps.payments apps.withdrawals apps.kyc apps.rooms apps.calls -v 1` → **77 tests ran: 74 passed, exactly the two known pre-existing calls-test failures (Agora patch-target/DEBUG-stub issues documented since Phase 2), 1 pre-existing SQLite skip (concurrency overspend test)** — matching the pinned expectations with no new version-, dependency-, or driver-induced failures and no assertion changes. Deprecation inventory captured from the same run: 6 `RemovedInDjango60Warning` occurrences, all `CheckConstraint.check is deprecated in favor of .condition` — consistent with the three wallet constraint sites being loaded from both model state and migration state; recorded, not silenced, as planned input for the pre-6.0 modernization pass.

Rollback posture is unchanged: restore the two files above and reinstall the prior pins (Django 4.2.16 / DRF 3.15.2 / cors-headers 4.4.0 / psycopg2-binary 2.9.9).

