# Shoply API Code Review

## Technical Findings and Recommended Fixes

This review is based on reading the application code. The deployed Render server was not tested because the available fetch tool could only open the bare URL, which returned an error. That response is expected if the application does not define a root (`/`) route.

Accordingly, the findings below are code-review observations, not results from live endpoint testing.

## 1. Fix First

### 1.1 Possible database driver mismatch

The requirements install `psycopg` (v3), but `config.py` only rewrites `postgres://` to `postgresql://`. SQLAlchemy interprets a plain `postgresql://` URL as a psycopg2 connection, which is not installed.

Confirm that Render's `DATABASE_URL` uses `postgresql+psycopg://`, or update `config.py` to rewrite the URL accordingly. Also verify that the application is not silently falling back to SQLite; otherwise, database data may be lost on redeploy.

### 1.2 Weak secret fallbacks

If `JWT_SECRET_KEY` is missing on Render, the application falls back to `dev-jwt-secret-change-me`. This makes token forgery possible.

Production startup should fail when required secrets are not configured.

### 1.3 Stock can be oversold

The order flow reads stock, checks availability, and then subtracts the quantity without locking the row. Concurrent orders can therefore both succeed when only one unit remains.

Use `SELECT ... FOR UPDATE` (for example, with `with_for_update()`) or a conditional `UPDATE` that only succeeds when `stock >= requested quantity`.

### 1.4 Stock checks can be skipped

Stock is stored only on product variations. An order without `variationId` is not checked against stock or deducted. A product with variations may also be purchased at its base price through this path.

Enforce variation selection and stock validation whenever a product has variations.

### 1.5 Payment re-initialization can orphan a paid order

Every call to `/payments/initialize` creates a new payment reference and overwrites the previous one. If the customer pays through the first link, the webhook may no longer be able to locate the order.

Preserve valid references and make initialization idempotent, or explicitly track multiple payment attempts.

### 1.6 Stock is never released

Stock is deducted when an order is placed, but there is no restoration if card payment is never completed.

Add order cancellation and payment-expiry handling that releases reserved stock safely and only once.

## 2. Should Fix

### 2.1 Cart endpoints are incomplete

The API currently provides `GET` and `/merge` (add-only) behavior. It needs server-side operations to update item quantities and remove items.

### 2.2 Invalid input can cause 500 responses

`int(entry.get("quantity"))` can raise an exception for non-numeric values. Non-list `items` or non-dictionary entries can also cause errors in cart and order handling.

Validate request payloads and return clear 4xx responses.

### 2.3 Unknown variation IDs are ignored

During cart merge, an invalid `variationId` is silently treated as if no variation was supplied.

Reject unknown variation IDs with a validation error.

### 2.4 Phone numbers are not normalized

Registration validates numbers after removing spaces and dashes but saves the original input. Login uses an exact match, so differently formatted versions of the same number may be treated as different users.

Normalize phone numbers before storing and comparing them.

### 2.5 No rate limiting

Login and registration endpoints should have rate limits to reduce brute-force attempts and automated abuse.

### 2.6 Database schema is patched manually

The `migrations/` directory is in `.gitignore`, and the application runs a raw `ALTER TABLE` statement at startup.

Commit proper Flask-Migrate migrations instead. Startup schema changes can also race when multiple Gunicorn workers start simultaneously.

### 2.7 Order IDs have a small namespace

Order IDs use `SHP-` followed by five random digits, giving only about 90,000 possible combinations.

Use a longer, collision-resistant identifier such as a UUID or a longer random token, backed by a database uniqueness constraint.

### 2.8 Payment initialization does not validate payment method

The payment initialization endpoint also accepts cash-on-delivery and bank-transfer orders.

Restrict it to supported online payment methods and validate the order's payment method before initializing a gateway transaction.

## 3. Minor Improvements

- Pin dependency versions in `requirements.txt`, particularly because the README specifies Flask 3.1.
- Add pagination to `/orders` and `/products` to avoid returning unbounded result sets.
- Replace the deprecated `User.query.get` pattern with SQLAlchemy 2-compatible `session.get` usage.
- Ensure `seed.py` is never run against production because it creates a demo user with a known password.
- Account for Render's free-tier cold starts. The service may sleep and take up to about a minute to wake, which can affect the first request from a mobile app.

## 4. Recommended Implementation Order

1. Correct and verify the PostgreSQL driver configuration on Render.
2. Remove insecure production secret fallbacks and validate required environment variables at startup.
3. Make stock reservation concurrency-safe.
4. Enforce variation selection and stock checks consistently.
5. Make payment initialization safe across retries and multiple payment attempts.
6. Implement stock release for failed, cancelled, or expired orders.

---

**Review limitation:** No live API endpoints were exercised as part of this review. Findings should be verified with automated tests and a controlled staging deployment before production changes.
