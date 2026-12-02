# Shoply API — Backend Review

Review of the `shoply-api-main` Flask backend (deployed at https://shoply-api-7wre.onrender.com).

> **Scope:** This is a code review only. The live endpoints were not called, so nothing here confirms how the deployed server behaves. Interactive docs are available at `/api/docs` once the Swagger update is deployed.

---

## 🔴 Fix first

### 1. Possible database driver mismatch
`requirements.txt` installs `psycopg` (v3), but `config.py` only rewrites `postgres://` to `postgresql://`. SQLAlchemy treats a plain `postgresql://` URL as **psycopg2**, which is not installed.

- Make sure the Render `DATABASE_URL` uses `postgresql+psycopg://`, **or** extend the rewrite in `config.py`.
- If the app is silently falling back to SQLite, all data is lost on every redeploy.

### 2. Weak secret fallbacks
If `SECRET_KEY` / `JWT_SECRET_KEY` are not set on Render, the app falls back to `dev-secret-key-change-me` and `dev-jwt-secret-change-me`. Anyone could forge login tokens.

- Fail at startup in production when either secret is missing.

### 3. Stock can be oversold
The order code reads stock, checks it, then subtracts, with no row lock. Two simultaneous orders can both succeed for the last unit.

- Use `with_for_update()` on the variation row, or a conditional `UPDATE ... SET stock = stock - :qty WHERE stock >= :qty`.

### 4. Stock checks can be skipped
Stock is stored only on variations.

- A product ordered without a `variationId` is never checked or reduced.
- A product that has variations can be bought at its base price by omitting `variationId`.
- Require `variationId` when a product has variations.

### 5. Re-initializing a payment can orphan a paid order
Each call to `POST /api/payments/initialize` generates a new reference and overwrites `payment_reference`. If the customer paid using the first link, the webhook cannot find the order.

- Reuse the existing reference while the order is unpaid, or keep a table of references per order.

### 6. Stock is never released
Stock is deducted when the order is placed. Nothing restores it if card payment never completes, and there is no cancel or expiry flow.

- Add order cancellation and a timeout for unpaid card/transfer orders that returns stock.

---

## 🟠 Should fix

| Area | Issue | Suggestion |
| :--- | :--- | :--- |
| Cart | Only `GET /api/cart` and `POST /api/cart/merge` exist (merge only adds). The app cannot change quantity or remove items server-side. | Add item update and delete endpoints. |
| Input handling | `int(entry.get("quantity"))` raises on non-numeric values. A non-list `items` or non-dict entry also crashes, in both cart and orders. | Validate types and return `400`. |
| Cart merge | An unknown `variationId` is silently treated as "no variation". | Reject it, or warn like the other cases. |
| Phone numbers | Registration validates the number with spaces/dashes removed but stores it as typed. Login does an exact match, so `0803 123 4567` and `08031234567` are different users. | Normalize on write and on lookup (also handle `+234`). |
| Auth | No rate limiting on login/register. JWTs last 7 days with no refresh or revocation. | Add Flask-Limiter; consider shorter tokens plus refresh. |
| Migrations | `migrations/` is in `.gitignore` and the app runs a raw `ALTER TABLE` on startup. With several gunicorn workers, startup patching can race. | Commit real Flask-Migrate migrations and drop the raw SQL. |
| Order IDs | `SHP-` plus 5 random digits is only about 90k combinations. | Use a longer ID. |
| Payments | `initialize` accepts orders of any payment method, including COD and transfer. | Restrict to `card` orders. |

---

## 🟡 Minor

- Pin versions in `requirements.txt` (the README says Flask 3.1, but nothing is pinned).
- `/api/orders` and `/api/products` have no pagination.
- `User.query.get` is deprecated in SQLAlchemy 2; use `db.session.get`.
- `seed.py` creates a demo user with a known password. Do not run it against production.
- Render's free tier sleeps and can take up to about a minute to wake, which a mobile app will notice on first launch.

---

## ✅ What's already solid

- Application factory with blueprints and a clear project layout.
- Prices, promo codes and delivery fees are recalculated on the server.
- Paystack secret stays server-side, and `verify` checks status, currency and exact amount.
- Webhook is authenticated with an HMAC SHA-512 signature and a constant-time compare.
- Address snapshots on orders keep past receipts accurate.
- Consistent JSON error responses for JWT failures, 404 and 500.

---

## Suggested order of work

1. Confirm the database URL and driver (#1) and set production secrets (#2).
2. Fix stock handling (#3, #4, #6).
3. Fix the payment reference flow (#5).
4. Add cart update/delete endpoints and input validation.
5. Commit migrations, add rate limiting, then pin dependencies.
