# Deployment & Operations Runbook

Guide for running `shoply-api` locally, configuring environment variables, deploying to Render, managing admin accounts, and troubleshooting common issues.

---

## Local Setup

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python seed.py
python run.py
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python seed.py
python run.py
```

`run.py` binds to `0.0.0.0:5000` with `debug=True`, making the API reachable at `http://localhost:5000/api` and from phones on the same Wi-Fi via `http://<LAN_IP>:5000/api`.

### Running Tests

```bash
pytest -v
```

> **Note:** `requirements.txt` contains runtime dependencies only (`flask`, `flask-sqlalchemy`, `flask-migrate`, `flask-jwt-extended`, `flask-cors`, `python-dotenv`, `requests`, `gunicorn`, `psycopg[binary]`, `flask-limiter`). If `pytest` is not installed in your venv, install it with `pip install pytest`. If using S3 presigned uploads (`/api/admin/uploads/presign`), install `boto3` as well.

---

## Environment Variables

Every variable below is read directly via `os.getenv(...)` in the codebase (`app/config.py`, `app/__init__.py`, `app/features/`, and `app/services/`).

| Variable | Required | Default | Source | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `FLASK_ENV` | Optional | `development` | `app/__init__.py`, `.env.example` | `development` or `production`. In `production`, startup fails if `SECRET_KEY` or `JWT_SECRET_KEY` are unset or left at dev defaults. |
| `SECRET_KEY` | **Prod** | `dev-secret-key-change-me` | `app/config.py`, `.env.example` | Flask signing secret. |
| `JWT_SECRET_KEY` | **Prod** | `dev-jwt-secret-change-me` | `app/config.py`, `.env.example` | `Flask-JWT-Extended` signing key (tokens expire after 7 days). |
| `DATABASE_URL` | **Prod** | `sqlite:///shoply.db` | `app/config.py`, `.env.example` | PostgreSQL URL in production (`postgres://` and `postgresql://` are rewritten to `postgresql+psycopg://` for psycopg 3). |
| `PAYSTACK_SECRET_KEY` | **Payments / Payouts** | `""` | `payments/routes.py`, `paystack_transfers.py`, `.env.example` | Paystack `sk_test_...` or `sk_live_...`. Used for checkout init/verify, webhook HMAC-SHA512 verification, Nigerian bank list/resolve, and rider transfers. |
| `ALLOWED_ORIGINS` | Recommended (Prod) | `https://uchekingsley.github.io,http://localhost:5173,http://localhost:8081,http://localhost:19006` | `app/__init__.py` | Comma-separated CORS origins allowed on `/api/*`. |
| `ADMIN_EMAIL` | Optional | `""` | `app/__init__.py` | If set with `ADMIN_PASSWORD` (min 6 chars), bootstraps or promotes this user to `admin` on app startup. |
| `ADMIN_PASSWORD` | Optional | `""` | `app/__init__.py` | Password for the bootstrapped admin account (min 6 chars). |
| `ADMIN_NAME` | Optional | `Shoply Admin` | `app/__init__.py` | Display name for the bootstrapped admin account. |
| `SUPABASE_URL` | Optional (Rider Uploads) | `""` | `supabase_storage.py` | Base URL for Supabase Storage (`rider-kyc` and `delivery-pod` private buckets). |
| `SUPABASE_SERVICE_ROLE_KEY` | Optional (Rider Uploads) | `""` | `supabase_storage.py` | Service role key used by the backend to create short-lived signed upload/read URLs. |
| `S3_BUCKET_NAME` | Optional (Admin Uploads) | `""` | `admin/routes.py` | AWS S3 bucket for `/api/admin/uploads/presign`. |
| `AWS_REGION` | Optional (Admin Uploads) | `us-east-1` | `admin/routes.py` | AWS region for S3 presigned URLs. |
| `RESEND_API_KEY` | Optional (Email OTP) | `""` | `notifications_sender.py` | Resend API key for 6-digit password reset emails. |
| `RESEND_FROM_EMAIL` | Optional (Email OTP) | `Shoply <no-reply@shoply.ng>` | `notifications_sender.py` | Sender address for Resend OTP emails. |
| `TERMII_API_KEY` | Optional (SMS OTP) | `""` | `notifications_sender.py` | Termii API key for Nigerian SMS password reset OTPs. |
| `TERMII_SENDER_ID` | Optional (SMS OTP) | `Shoply` | `notifications_sender.py` | Sender ID for Termii SMS messages. |

---

## Render Deployment & CORS

1. **Start Command (`Procfile`):**
   ```text
   web: gunicorn "app:create_app()"
   ```
2. **Production URL:** `https://shoply-api-7wre.onrender.com`
3. **Database:** Attach a PostgreSQL database and set `DATABASE_URL`. `app/config.py` automatically normalizes `postgres://` and `postgresql://` prefixes to `postgresql+psycopg://`. On startup, `create_app()` runs `db.create_all()` plus `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements to keep existing tables aligned.
4. **Required Env Vars on Render:**
   - `FLASK_ENV=production`
   - `SECRET_KEY` (long random string)
   - `JWT_SECRET_KEY` (long random string)
   - `DATABASE_URL`
   - `PAYSTACK_SECRET_KEY`
5. **CORS (`ALLOWED_ORIGINS`):**
   Set `ALLOWED_ORIGINS` to include every browser origin calling `/api/*` (no trailing slash), for example:
   ```text
   https://uchekingsley.github.io,http://localhost:5173
   ```
   Remember that GitHub Pages serves `shoply-admin` from the origin `https://uchekingsley.github.io` (not including the `/shoply-admin/` path).
6. **Paystack Webhook URL:** Configure Paystack to send `charge.success`, `transfer.success`, `transfer.failed`, and `transfer.reversed` events to:
   ```text
   https://shoply-api-7wre.onrender.com/api/payments/webhook
   ```

---

## Admin Account Management (`create-admin` CLI)

In addition to `ADMIN_EMAIL` / `ADMIN_PASSWORD` startup bootstrapping, `app/__init__.py` registers an interactive Flask CLI command to create a new admin or promote an existing user:

```bash
export FLASK_APP="app:create_app"
flask create-admin
```

On Windows PowerShell:

```powershell
$env:FLASK_APP = "app:create_app"
flask create-admin
```

It prompts for:
- `Admin email`
- `Full name` (default: `Shoply Admin`)
- `Password (min 6 chars)` (hidden input)

If the email already exists, the user's `role` is updated to `"admin"` and their password is reset.

---

## Troubleshooting

### Render Free-Tier Cold Starts
- Free Render web services spin down after inactivity. The first request after idle may take 30–60 seconds to respond.
- Ping `GET https://shoply-api-7wre.onrender.com/api/health` to verify the service is awake, and configure reasonable client request timeouts in mobile/web apps.

### PostgreSQL Idle Connections & `pool_pre_ping`
- If PostgreSQL closes an idle connection (common on managed/serverless Postgres), SQLAlchemy can throw `SSL SYSCALL error: EOF detected` or `OperationalError` on the next request.
- **`app/config.py` does not currently set `SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}`.** If you encounter stale connection errors in production, adding `pool_pre_ping: True` (and optionally `pool_recycle`) to `Config` in `app/config.py` ensures SQLAlchemy tests pooled connections before using them.

### Password Reset OTP & Rate Limiting Notes
- **In-memory OTP store:** `_RESET_CODES` in `app/features/auth/routes.py` is stored in Python process memory. Codes expire after 15 minutes, are lost on server restart/redeploy, and are **not shared** across multiple Gunicorn workers.
- **OTP delivery:** If `RESEND_API_KEY` or `TERMII_API_KEY` is unset, `POST /api/auth/forgot-password` still returns `200 OK` and silently skips dispatch (logging an info line).
- **Known code note:** `reset_password()` in `app/features/auth/routes.py` currently calls `generate_password_hash(new_password)` directly instead of `user.set_password(new_password)` without importing `generate_password_hash` — ensure this is fixed before relying on `/api/auth/reset-password` in production.
- **In-memory rate limiter:** `Flask-Limiter` in `app/extensions.py` uses `storage_uri="memory://"`. Limits reset on restart and apply per worker process. On `429 Too Many Requests`, wait for the 1-minute window to expire before retrying (`forgot-password`, `reset-password`, `change-password`, and `withdrawals` are limited to `5/min`; `register`, `login`, `verify-reset-code`, `payments/initialize`, `rider/register`, and `deliveries/<id>/complete` to `10/min`; `payments/verify` and `rider/uploads/sign` to `20/min`).

### Uploads Not Working
- **Rider KYC / POD (`POST /api/rider/uploads/sign`):** Returns `503` if `SUPABASE_URL` or `SUPABASE_SERVICE_ROLE_KEY` is missing. Ensure private buckets named `rider-kyc` and `delivery-pod` exist in Supabase Storage.
- **Admin Product Images (`POST /api/admin/uploads/presign`):** Returns `500` if `S3_BUCKET_NAME` is unset or `boto3` is not installed.
