# Bondly — Infrastructure Recovery & Free Hosting Assessment

- Date: 2026-12-16 · Mode: assessment only. No AWS resource was created, started, stopped, terminated, or modified; no Elastic IP was allocated or released; no DNS change; no deployment; no Django/Flutter source modification; no database migration; nothing committed or pushed; no operation that could incur charges was performed.
- Currency conversions use an approximate ₹90 = US$1 rate and are labeled as estimates throughout.

---

## 1. AWS recovery findings (Phase 1)

### What was actually verified locally

- **AWS CLI is not installed** on this Windows machine (`aws` is not recognized in PowerShell). Consequently `sts get-caller-identity`, region discovery, and every resource query (EC2/EBS/EIP/RDS/security groups) could not be executed from here.
- **No `~/.ssh/config` exists**, so the `bondly-backend` SSH alias is not defined on this machine. That alias likely lived on the machine/user profile used for the old deployment, or has since been removed.
- The backend directory contains **only `.env.example`** — no real `.env` file with credentials — so nothing sensitive was (or needed to be) printed.
- Repo evidence of the old EC2 deployment: `bondly_backend/deploy.sh`, `bondly_backend/bondly.service.example`, `bondly_backend/nginx.conf.example`, `bondly_backend/README.md`, `bondly_backend/.env.example` (references to `/home/ubuntu/...` and `YOUR_EC2_ELASTIC_IP`), and the Flutter placeholder `lib/services/api_service.dart:21` (`BONDLY_API_URL=http://YOUR_EC2_ELASTIC_IP:8000`).

**Important:** the absence of the CLI and the SSH alias says nothing about whether the EC2 instance, Elastic IP, volumes, or the AWS account still exist. Treat the account state as unknown until the console checks below are done.

### Exact checklist to run in the AWS Console (read-only; do this first)

1. **Billing → Bills and Cost Explorer (last 6 months).** If any non-zero line items exist, resources are still billable. Note whether the account is on the legacy Free Tier or the post-July-2025 credits-based Free plan ([AWS Free Tier FAQ](https://aws.amazon.com/free/free-tier-faqs/)).
2. **EC2 → Instances (every region, especially `ap-south-1` Mumbai and `us-east-1`).** Record instance ID, state (`stopped` vs `terminated`), type (likely `t2.micro`/`t3.micro`), and region. `terminated` means nothing to recover; `stopped` still incurs EBS charges.
3. **EC2 → Elastic IPs.** Any *allocated* address is billed ~US$0.005/hour (~US$3.6 ≈ ₹330/month) whether or not it is associated — including unassociated ones ([context on public IPv4 charging since Feb 2024](https://dev.to/aiunplugged/aws-free-tier-in-2026-what-actually-stays-free-5bcp)). Record allocation IDs and association state for a later, explicitly approved release decision.
4. **EC2 → Volumes and Snapshots.** Volumes attached to stopped instances still bill (~US$0.08–0.10/GB-month gp3). Record size, state, and attachments.
5. **RDS / Aurora / any managed DB.** Confirm none exists; a running RDS instance would be the single largest charge risk.
6. **Security Groups / Key Pairs.** Record names; do not delete anything yet — reuse may be intended if EC2 recovery is chosen.
7. **Set a ₹0-equivalent budget alert** (Billing → Budgets, e.g. US$1) before any recovery work, so a mistake pages you instead of billing silently.
8. If credentials later get configured, the equivalent CLI reads are `aws sts get-caller-identity`, `aws ec2 describe-instances/describe-addresses/describe-volumes/describe-snapshots`, `aws rds describe-db-instances`, each with the relevant `--region`.

### Charge-risk verdict (pending the console check)

- A stopped EC2 instance with an allocated Elastic IP and an 8 GB volume plausibly leaks **≈ ₹390–480/month** right now (EIP ~₹330 + gp3 volume ~₹60–150).
- Recovering and running it 24/7 costs roughly **₹1,050–1,200/month** (t-class micro ~US$7.6/mo compute [priced ~US$0.0104/hr in us-east-1](https://www.economize.cloud/resources/aws/pricing/ec2/t3.micro/), plus EBS and IPv4). The new-account Free plan no longer blankets EC2 for 12 months — it grants US$100 at signup plus up to US$100 more over a 6-month Free plan ([AWS Free Tier page](https://aws.amazon.com/free/), [FAQ](https://aws.amazon.com/free/free-tier-faqs/)); an older, legacy-tier account may retain old allowances, which the console check will reveal.

---

## 2. Free hosting comparison (Phase 2)

Verified against current provider pages/docs and 2026 coverage; provider marketing pages are inherently self-favorable, so limitations below lean on docs and independent write-ups.

| Option | Free eligibility today | Card required? | Sleeps? | Durable DB | HTTPS + stable URL | Background/WebSockets | Suitability | Overrun behavior |
|---|---|---|---|---|---|---|---|---|
| Recover old AWS EC2 | Not free unless legacy tier/credits cover it | Card already on file | No if left running | EBS volume persists | Yes (EIP; HTTPS needs domain+cert) | Full VM | Production-class, not ₹0 | Metered billing; stopped state still leaks EIP/EBS |
| Fresh AWS EC2 (new account) | US$100 + up to US$100 credits, 6-month Free plan ([AWS](https://aws.amazon.com/free/)) | Yes | No | EBS persists | Yes | Full VM | Dev/test on credits only | Plan ends or suspends when credits/6 months expire ([summary](https://unifiedpathmedia.hashnode.dev/aws-free-tier-in-2026-what-s-actually-free-and-what-quietly-suspends-your-account)) |
| Oracle Cloud Always Free | ARM A1 now **2 OCPU / 12 GB total** (halved from 4/24; 1,500 OCPU-hrs/month) ([OCI docs](https://docs.oracle.com/iaas/Content/FreeTier/freetier.htm), [change report](https://dev.to/karthik_yk/oracles-famous-free-4-core24gb-arm-tier-is-now-2-core12gb-check-the-docs-2jln)); also two x86 micro VMs and ~200 GB block storage ([resource reference](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm)) | Yes — credit/debit card ([Oracle FAQ](http://www.oracle.com/bz/cloud/free/faq.html)); some recognized users get a cardless accelerated flow ([Oracle blog](https://blogs.oracle.com/apex/getting-started-with-oracle-cloud-free-tier-always-free-services-including-oracle-autonomous-database)) | No | Yes (VM disk + optional local Postgres) | Yes with Caddy/Nginx + Let's Encrypt; needs a domain (free DuckDNS works) | Full VM | Best ₹0 always-on; production-capable for this scale | Above Always Free limits bills only the excess; quotas settable ([docs](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm)); idle Always Free compute can be disabled/reclaimed ([forum evidence](https://forums.oracle.com/ords/apexds/post/always-free-compute-instance-disabled-request-for-review-an-5487)) |
| Render free web service | 750 hrs/month shared, 512 MB/0.1 CPU ([Render free docs](https://render.com/docs/free), [Django hosting page](https://render.com/hosting/django)) | No card needed for free web services (verify at signup; Postgres-free history varied) | Spins down after 15 idle min, ~1 min wake ([Render article](https://render.com/articles/do-render-apps-sleep-or-have-cold-starts)) | Free Postgres **expires in 30 days** (+14-day grace) ([changelog](https://render.com/changelog/free-postgresql-instances-now-expire-after-30-days-previously-90)); pair with Neon instead | Yes (`*.onrender.com`) | WebSockets allowed but also spin down; background workers are paid features | Dev/test; demo with sleep caveat | Hard limits, no surprise bills; overages require an explicit upgrade |
| Koyeb free instance | One 512 MB/0.1 vCPU instance, 100 GB egress ([Koyeb pricing FAQ](https://www.koyeb.com/docs/faqs/pricing), [free-instance roundup](https://xcloud.host/best-free-docker-hosting/)) | No card for free tier (verify at signup) | Sleeps after ~60 idle minutes, wakes in seconds ([community confirmations](https://community.koyeb.com/t/deployment-keeps-sleeping/3300)) | None built-in; use Neon | Yes (`*.koyeb.app`) | Containers; WebSockets generally supported; single free service | Dev/test; lighter sleep penalty than Render | Usage beyond allowances is metered — set spend alerts if a card is added |
| Fly.io Free plan | US$5 of usage/month on the Free plan; US$1 credit without a card ([Fly free plan docs](https://docs.fly.io/about/free-plan)); smallest always-on machine ~US$2.19/30d ([pricing docs](https://fly.io/docs/about/pricing/), [free waiver](https://docs.fly.io/about/free-waiver)) | Card required to unlock the US$5 monthly allowance | Can run always-on within allowance | 1 GB persistent volumes; managed Postgres ~US$4/mo (exceeds allowance with the machine — use Neon) | Yes (`*.fly.dev`) | Full containers, background machines, WebSockets | Dev/test and light always-on demo | Bills under US$5 are waived; beyond that, Pay-As-You-Go metering |
| PythonAnywhere free | 1 web app, 1 worker, 100 CPU-seconds, **512 MB disk**, web app expires monthly and must be renewed ([features page](https://help.pythonanywhere.com/pages/FreeAccountsFeatures/), [plan-change posts](https://blog.pythonanywhere.com/221/), [expiry post](https://blog.pythonanywhere.com/129/)) | No | App stays up (no cold start) but CPU-capped | SQLite on 512 MB disk only | Yes (`*.pythonanywhere.com`) | No SSH/scheduled tasks on new free accounts; no WebSockets on WSGI hosting | **Not viable for Bondly** (disk, outbound allowlist for Firebase) | Hard caps; upgrade ~US$5–10/mo |
| Local Windows PC + Cloudflare Tunnel | Genuinely free; quick tunnels need no account; named tunnels free with a Cloudflare account | No | Only when your PC sleeps | Local Postgres/SQLite persists fully | HTTPS URL; quick-tunnel URLs are ephemeral, named tunnels stable | Full local process | Dev/testing; demo only while PC runs | None (no billing) |

**Free Postgres pairing** (needed by any host without durable disk): Neon Free now provides ~1 GB storage per project with scale-to-zero (~0.5 s cold start) and many projects ([comparison](https://neon.com/guides/neon-vs-supabase-free-plan), [free-tier roundup](https://dev.to/abhijais1/free-postgres-hosting-in-2026-every-free-tier-and-where-each-one-stops-2490)); Supabase Free allows two projects that pause after a week of inactivity. Prefer Neon for an always-available API database.

---

## 3. Bondly compatibility findings (Phase 3)

Read-only inspection of the backend; nothing was changed.

- **Runtime**: local interpreter is Python 3.13.7 with Django 4.2.16 pinned (`requirements.txt`). Django 4.2's supported Python range tops out at 3.12 — the project currently runs ahead of the support matrix (it passes tests locally, but hosts should pin **Python 3.12** deliberately; Render honors a `PYTHON_VERSION` env var, Oracle Ubuntu images ship 3.12, Fly lets you choose a base image). Django 4.2 LTS extended support ends April 2026 — plan the 5.2 upgrade independently of hosting.
- **Dependencies** (`requirements.txt`): all wheel-friendly (`psycopg2-binary`, `Pillow`, `firebase-admin`, `razorpay`, `gunicorn`, `whitenoise`, `agora-token-builder`). No compilation toolchain is required on any Linux host.
- **Environment contract** (`.env.example`, `settings.py`): `SECRET_KEY`, `DEBUG` (defaults **True** — must be `False` on any public host), `ALLOWED_HOSTS`, `DATABASE_URL` (PostgreSQL URL or SQLite fallback), Firebase Admin credentials via **either** a JSON file path (`FIREBASE_CREDENTIALS_PATH=/home/ubuntu/...` — EC2-specific path, must be relocated per host) **or** individual env vars (host-agnostic; recommended for PaaS), Agora/Razorpay keys, `CORS_ALLOWED_ORIGINS`, and the wallet-bonus cutoffs. No real `.env` exists locally, so secrets must be re-provisioned on whichever host is chosen.
- **Database**: `settings.py` parses a `postgres://` `DATABASE_URL` into a Postgres config, else falls back to SQLite. Phase 2A added complete initial migrations for all seven apps and verified them on fresh databases — a brand-new host needs only `manage.py migrate`. On ephemeral-filesystem hosts (Render/Koyeb free) SQLite would vanish on each deploy/restart, so a free Neon Postgres URL is the correct pairing; on a VM, local Postgres (or SQLite on persistent disk) is fine.
- **Static/media**: WhiteNoise with manifest storage plus `collectstatic` (`deploy.sh` already does this); Django admin statics therefore work on PaaS hosts without Nginx. Media storage is unused by current code paths.
- **Server topology**: Gunicorn sync workers with a systemd unit and Nginx reverse proxy — these three files are **EC2/VM-specific** and are simply not used on Render/Fly/Koyeb, which run their own build/start commands. No code change is needed to skip them.
- **WebSockets/background tasks**: none are used; the API is plain DRF request/response. Sleep/spin-down platforms therefore remain functionally correct — the only cost is cold-start latency on the Flutter app's first call.
- **Integrations**: Firebase ID-token verification needs outbound HTTPS to Google APIs from the host (rules out PythonAnywhere's allowlisted free tier); Razorpay order creation needs outbound HTTPS plus keys, and the webhook endpoint requires a stable public HTTPS URL registered in the Razorpay dashboard (test keys are fine for demos; live keys need KYCed Razorpay onboarding — independent of hosting); Agora token generation returns 503 without credentials under `DEBUG=False`, which is acceptable until calls are wired.
- **Flutter side**: `lib/services/api_service.dart:21` reads `BONDLY_API_URL` via `String.fromEnvironment` with the EC2 placeholder default; pointing builds at any new host is a `--dart-define` flag per the backend README — no code edit required.
- **EC2-specific couplings found** (all in examples/docs, not runtime code): `/home/ubuntu/...` paths in `.env.example`, `deploy.sh`, `bondly.service.example`, `nginx.conf.example`, README URLs, and the Flutter default URL constant above. Migration to any non-EC2 host is documentation/config work only.

**Compatibility verdict**: the backend runs unchanged on Render, Fly, Koyeb, and any Linux VM (Oracle/AWS) provided Python 3.12, env-var Firebase credentials, a real `DATABASE_URL` on ephemeral hosts, `DEBUG=False`, and host-appropriate `ALLOWED_HOSTS`. PythonAnywhere free fails on disk footprint and outbound networking.

---

## 4. Comparison table & recommendation (Phase 4)

### Monthly cost snapshot (estimates, ₹90 ≈ US$1)

| Option | Realistic ₹/month now | Sleep/cold start | Data durability | Ops burden |
|---|---|---|---|---|
| Recover old EC2 (running) | ~₹1,050–1,200 + any leaked EIP/volumes while stopped | none | EBS persists | highest |
| Keep old EC2 stopped as-is | ~₹390–480 leak | n/a | volumes persist | none |
| Fresh EC2 on new-account credits | ₹0 for ≤6 months, then ~₹1,100 | none | EBS persists | high |
| Oracle Always Free VM | ~₹0 (optional domain ~₹0–80 amortized) | none | VM disk persists | medium (server admin) |
| Render free + Neon free | ₹0 | ~1 min after 15 idle min | Neon Postgres | low |
| Koyeb free + Neon free | ₹0 | seconds after ~60 idle min | Neon Postgres | low |
| Fly Free plan + Neon free | ₹0 within US$5 allowance | none (always-on $2.19 machine fits) | volume + Neon | medium-low |
| Local PC + Cloudflare tunnel | ₹0 | when PC sleeps | full local disk | low (PC uptime) |
| Render Starter (future) | ~₹630 | none | managed Postgres extra | low |

### Recommendations

1. **Best ₹0 for development and testing — Render free web service + Neon free Postgres.** Zero card, Git-connected deploys, WhiteNoise statics, migrations run in the build, env-var Firebase credentials, `DEBUG=False`, `ALLOWED_HOSTS=<app>.onrender.com`, `DATABASE_URL` from Neon. The 15-minute spin-down and ~1-minute wake are irrelevant for development and acceptable for internal testing; Neon's ~0.5 s compute wake is negligible. Keep local `runserver` usage as the zero-latency inner loop.
2. **Best stable demonstration for users — Oracle Cloud Always Free VM (fallback: Fly.io Free plan).** The A1 allocation (2 OCPU/12 GB) comfortably runs Django + Gunicorn + local Postgres behind Caddy with automatic Let's Encrypt certificates on a free DuckDNS domain, stays awake, and supports the Razorpay webhook URL requirement — the property every spinning-down free tier lacks. Accept the three frictions: a card at signup, possible A1 capacity retries, and idle-reclamation hygiene (keep the VM visibly active; Oracle may disable idle Always Free compute). If you cannot or will not provide a card, the fallback is Fly's Free plan with the US$5 monthly allowance covering an always-on shared-CPU machine plus Neon for Postgres.
3. **Best future production when a budget exists — managed PaaS first (Render Starter/Railway-class, ~₹630–2,000/month), AWS EC2 + RDS only if you want raw control.** Bondly is a single-maintainer financial service; a managed platform with zero-downtime deploys, managed Postgres, and no SSH upkeep beats self-managed EC2 at this scale. If AWS is preferred regardless: ap-south-1 `t3.small` + RDS Postgres + Elastic IP + domain is a ~₹2,500–4,000/month envelope — but do not default to AWS simply because the old deployment used it.

### Risk register (top items)

- **AWS silent leakage**: allocated EIPs and stopped-instance volumes bill monthly regardless of use — resolve via the console checklist before anything else; releasing resources requires your explicit approval and will be proposed separately with exact IDs.
- **Oracle idle reclamation and capacity**: idle Always Free VMs have been disabled in the wild, and A1 capacity can require retries; mitigation is steady real usage and, if needed, the x86 micro VMs as a stopgap.
- **Ephemeral-platform data loss**: any SQLite on Render/Koyeb free disks disappears on redeploy — Neon (or a Fly volume) is mandatory, not optional.
- **Secret hygiene on new hosts**: only `.env.example` exists locally; regenerate `SECRET_KEY`, use env-var Firebase credentials rather than copying the old EC2 JSON path, and never commit the resulting `.env`.
- **Python/Django support drift**: pin hosts to Python 3.12 and schedule the Django 5.2 LTS upgrade before April 2026 support end.
- **Firebase/Razorpay/Agora operational dependencies**: Razorpay webhooks need the stable HTTPS host from recommendation 2 before payments can be demonstrated end-to-end; Agora stays 503-without-credentials until calls are wired.

### Exact next steps (each awaits your approval; nothing has been executed)

1. Run the AWS console checklist above; paste back instance ID/state/region, allocated EIPs, volume/snapshot inventory, and last-6-month bill totals.
2. Decide the disposition of any leaked AWS resources (release EIP / delete volumes / terminate or keep the stopped instance) — I will then produce a precise, itemized change plan with IDs before anything is touched.
3. Approve the dev host: create the Render free service + Neon free Postgres, pin `PYTHON_VERSION=3.12`, set the env matrix (`DEBUG=False`, `ALLOWED_HOSTS`, `DATABASE_URL`, Firebase env-var credentials, Razorpay test keys, Agora left unset), run migrations on first deploy, and point Flutter builds with `--dart-define=BONDLY_API_URL=https://<app>.onrender.com`.
4. If a card is acceptable, approve the Oracle Always Free path for the stable demo (VM provisioning, Caddy + Let's Encrypt on a DuckDNS name, local Postgres, systemd unit adapted from `bondly.service.example` with non-EC2 paths, Firebase env-var credentials); otherwise approve the Fly Free-plan fallback.
5. Register the chosen stable HTTPS URL as the Razorpay webhook endpoint (test mode) and rotate `SECRET_KEY`/Firebase service account access if the old EC2 host ever held them.

Sources consulted: [Render free docs](https://render.com/docs/free), [Render spin-down behavior](https://render.com/articles/do-render-apps-sleep-or-have-cold-starts), [Render Postgres 30-day expiry changelog](https://render.com/changelog/free-postgresql-instances-now-expire-after-30-days-previously-90), [Render Django hosting](https://render.com/hosting/django), [OCI Free Tier docs](https://docs.oracle.com/iaas/Content/FreeTier/freetier.htm), [OCI Always Free resource reference](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm), [Oracle free-tier signup FAQ](http://www.oracle.com/bz/cloud/free/faq.html), [Oracle A1 halving analysis](https://dev.to/karthik_yk/oracles-famous-free-4-core24gb-arm-tier-is-now-2-core12gb-check-the-docs-2jln), [Oracle idle-disable forum thread](https://forums.oracle.com/ords/apexds/post/always-free-compute-instance-disabled-request-for-review-an-5487), [AWS Free Tier page](https://aws.amazon.com/free/), [AWS Free Tier FAQ](https://aws.amazon.com/free/free-tier-faqs/), [AWS 2026 free-tier change summaries](https://dev.to/aiunplugged/aws-free-tier-in-2026-what-actually-stays-free-5bcp), [EC2 t3.micro pricing reference](https://www.economize.cloud/resources/aws/pricing/ec2/t3.micro/), [Koyeb pricing FAQ](https://www.koyeb.com/docs/faqs/pricing), [Koyeb sleep thread](https://community.koyeb.com/t/deployment-keeps-sleeping/3300), [Fly.io free plan](https://docs.fly.io/about/free-plan), [Fly.io pricing](https://fly.io/docs/about/pricing/), [Fly under-$5 waiver](https://docs.fly.io/about/free-waiver), [PythonAnywhere free-account features](https://help.pythonanywhere.com/pages/FreeAccountsFeatures/), [PythonAnywhere plan changes](https://blog.pythonanywhere.com/221/), [Neon vs Supabase free plans](https://neon.com/guides/neon-vs-supabase-free-plan), [free Postgres roundup 2026](https://dev.to/abhijais1/free-postgres-hosting-in-2026-every-free-tier-and-where-each-one-stops-2490). Provider facts are paraphrased from these pages for licensing compliance; pricing figures marked as estimates.
