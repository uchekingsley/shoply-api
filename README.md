# Shoply API — Nigerian E-Commerce Backend

A Flask REST API powering the **Shoply** mobile app (`uchekingsley/shoply`), featuring JWT authentication, Nigerian phone normalization, forgot-password OTP flow, product catalog, verified reviews, server-side cart & promo validation, order management, Paystack payment verification & webhooks, and interactive Swagger / OpenAPI 3.0 documentation.

- **Production Base URL:** `https://shoply-api-7wre.onrender.com`
- **Admin Dashboard:** `https://uchekingsley.github.io/shoply-admin/` (`uchekingsley/shoply-admin`)
- **Swagger UI:** `https://shoply-api-7wre.onrender.com/api/docs`
- **OpenAPI Spec:** `https://shoply-api-7wre.onrender.com/api/openapi.json`

---

## 🛠 Tech Stack

- **Framework:** Flask `3.1` (Application Factory pattern in `app/__init__.py`)
- **Database & ORM:** SQLAlchemy `2.1` + Flask-Migrate / Alembic + PostgreSQL (`psycopg 3`) / SQLite (dev)
- **Authentication:** `Flask-JWT-Extended` (Bearer JWT) + Werkzeug password hashing
- **Security & Rate Limiting:** `Flask-Limiter`, `Flask-CORS`, HMAC-SHA512 Paystack webhook verification
- **Deployment:** Gunicorn on Render (`uchekingsley/shoply-api`)

---

## 📁 Project Structure

```text
backend/
├── app/
│   ├── __init__.py          # App factory, root route (/), JWT & JSON error handlers
│   ├── config.py            # Environment configs (development, production)
│   ├── extensions.py        # db, migrate, jwt, cors, limiter
│   ├── models/              # User, DeliveryAddress, Category, Product, Review, Order, CartItem
│   └── routes/
│       ├── auth.py          # Register, Login, Me, Update Profile, Forgot/Reset Password
│       ├── admin.py         # Admin RBAC: Orders, Products, Stock, Banners, Promos, Staff
│       ├── catalog.py       # Products, Categories, Banners, Similar Products, Reviews
│       ├── cart.py          # Cart CRUD, Guest Cart Merge, Promo Validation
│       ├── orders.py        # Order Creation, Listing, Detail, Cancel Order
│       ├── notifications.py # In-app customer notifications
│       ├── payments.py      # Paystack Initialize, Server Verify, HMAC Webhook
│       ├── addresses.py     # Nigerian Delivery Address CRUD
│       ├── wishlist.py      # Wishlist Toggle & Listing
│       ├── docs.py          # OpenAPI 3.0 JSON & Swagger UI (/api/docs)
│       └── health.py        # Health Check (/api/health)
├── run.py                   # Entry point
├── seed.py                  # Database seeder (categories, products, demo data)
└── requirements.txt
```

---

## 🔌 API Endpoints Overview

| Group | Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Root** | `GET` | `/` | Public | Service status & links to `/api/health` and `/api/docs` |
| **Health** | `GET` | `/api/health` | Public | API & database health check |
| **Docs** | `GET` | `/api/docs` | Public | Interactive Swagger UI |
| **Docs** | `GET` | `/api/openapi.json` | Public | OpenAPI 3.0.3 JSON specification |
| **Auth** | `POST` | `/api/auth/register` | Public | Register with `firstName`/`lastName`, email/phone & password |
| **Auth** | `POST` | `/api/auth/login` | Public | Sign in with email or Nigerian phone number |
| **Auth** | `GET` | `/api/auth/me` | JWT | Get authenticated user profile |
| **Auth** | `PATCH` | `/api/auth/me` | JWT | Update `firstName`, `lastName`, `email`, `phoneNumber` |
| **Auth** | `POST` | `/api/auth/forgot-password` | Public | Generate 6-digit password reset code (rate-limited) |
| **Auth** | `POST` | `/api/auth/verify-reset-code` | Public | Validate 6-digit reset code |
| **Auth** | `POST` | `/api/auth/reset-password` | Public | Set new password using verified code |
| **Auth** | `POST` | `/api/auth/change-password` | JWT | Change authenticated user password |
| **Catalog** | `GET` | `/api/categories` | Public | List product categories |
| **Catalog** | `GET` | `/api/banners` | Public | List promotional home banners |
| **Catalog** | `GET` | `/api/products` | Public | List products with search & category filters |
| **Catalog** | `GET` | `/api/products/<id>` | Public | Get product details |
| **Catalog** | `GET` | `/api/products/<id>/similar` | Public | Same-category + top-rated fallback suggestions |
| **Reviews** | `GET` | `/api/products/<id>/reviews` | Public | List product reviews |
| **Reviews** | `POST` | `/api/products/<id>/reviews` | JWT | Submit a rating & review |
| **Cart** | `GET` | `/api/cart` | JWT | Fetch persisted cart |
| **Cart** | `POST` | `/api/cart/merge` | JWT | Merge guest cart items after sign-in |
| **Cart** | `PATCH` | `/api/cart/<item_id>` | JWT | Update cart item quantity |
| **Cart** | `DELETE` | `/api/cart/<item_id>` | JWT | Remove item from cart |
| **Cart** | `POST` | `/api/cart/validate-promo` | Public | Validate promo codes (`SHOPLY10`, `NAIJA5000`, `FREESHIP`) |
| **Orders** | `GET` | `/api/orders` | JWT | List user orders (paginated) |
| **Orders** | `GET` | `/api/orders/<id>` | JWT | Get single order details |
| **Orders** | `GET` | `/api/orders/<id>/tracking` | JWT | Live rider GPS, delivery PIN & timeline step |
| **Orders** | `POST` | `/api/orders` | JWT | Create order & compute Naira totals/delivery fee |
| **Orders** | `PATCH` | `/api/orders/<id>/cancel` | JWT | Cancel a `Processing` order |
| **Payments** | `POST` | `/api/payments/initialize` | JWT | Initialize Paystack transaction in kobo (`total * 100`) |
| **Payments** | `GET` | `/api/payments/verify/<ref>` | JWT | Verify Paystack transaction server-to-server |
| **Payments** | `POST` | `/api/payments/webhook` | HMAC | Idempotent Paystack `charge.success` webhook |
| **Addresses** | `GET` | `/api/addresses` | JWT | List saved Nigerian delivery addresses |
| **Addresses** | `POST` | `/api/addresses` | JWT | Create a new Nigerian delivery address |
| **Addresses** | `PATCH` | `/api/addresses/<id>/default` | JWT | Set an address as default |
| **Addresses** | `DELETE` | `/api/addresses/<id>` | JWT | Delete a saved delivery address |
| **Wishlist** | `GET` | `/api/wishlist` | JWT | List wishlist items |
| **Wishlist** | `POST` | `/api/wishlist/<product_id>` | JWT | Add a product to wishlist |
| **Wishlist** | `DELETE` | `/api/wishlist/<product_id>` | JWT | Remove a product from wishlist |
| **Notifications** | `GET` | `/api/notifications` | JWT | List user notifications & unread count |
| **Admin** | `GET` | `/api/admin/analytics` | Admin | Revenue, order status counts & low-stock summary |
| **Admin** | `GET / PATCH` | `/api/admin/orders`, `/api/admin/orders/<id>/status` | Admin | List orders & update fulfillment status |
| **Admin** | `POST / PATCH / DELETE` | `/api/admin/products`, `/api/admin/products/<id>` | Admin | Catalog CRUD & variation stock updates |
| **Admin** | `GET / POST / PATCH / DELETE` | `/api/admin/banners`, `/api/admin/banners/<id>` | Admin | Manage home carousel banners |
| **Admin** | `GET / POST` | `/api/admin/categories`, `/api/admin/promos`, `/api/admin/staff` | Admin | Manage categories, promos & admin accounts |
| **Admin** | `POST` | `/api/admin/uploads/presign` | Admin | Generate validated S3 presigned image upload URL |
| **Admin** | `GET / PATCH` | `/api/admin/riders`, `/api/admin/riders/<id>/status` | Admin | List riders & approve/reject/suspend KYC |
| **Admin** | `GET` | `/api/admin/riders/<id>/documents`, `/api/admin/deliveries/<id>/pod` | Admin | Signed Supabase URLs for KYC docs & POD photos |
| **Admin** | `GET / POST` | `/api/admin/deliveries`, `/api/admin/deliveries/<id>/assign`, `/reassign` | Admin | Monitor deliveries & assign/reassign riders |
| **Admin** | `GET` | `/api/admin/rider-payouts` | Admin | Audit rider withdrawal payouts & Paystack transfers |
| **Rider** | `POST / GET` | `/api/rider/register`, `/api/rider/me` | Rider | Register rider profile & fetch own profile |
| **Rider** | `PATCH / POST` | `/api/rider/availability`, `/api/rider/location`, `/api/rider/device-token` | Rider | Go online/offline, stream GPS & register Expo push token |
| **Rider** | `POST / PATCH` | `/api/rider/uploads/sign`, `/api/rider/kyc`, `/api/rider/vehicle` | Rider | Signed Supabase uploads, KYC submission & vehicle info |
| **Rider** | `GET / PATCH` | `/api/rider/deliveries`, `/api/rider/deliveries/<id>/respond`, `/status` | Rider | Active deliveries, accept/reject offers & PIN completion |
| **Rider** | `GET / POST` | `/api/rider/wallet`, `/api/rider/banks/list`, `/banks`, `/withdrawals` | Rider | Wallet ledger, bank accounts & Paystack withdrawals |
| **Rider** | `GET / POST` | `/api/rider/support-tickets` | Rider | Rider support tickets & issue reporting |

### Example Response (`GET /api/health`)

```json
{
  "status": "ok",
  "service": "shoply-api",
  "market": "Nigeria",
  "currency": "NGN"
}
```

---

## 🛡️ Authentication & Role-Based Access Control (RBAC)

- **Customer vs. Admin:** All `/api/admin/*` routes use `@admin_required`, verifying both a valid JWT Bearer token and `user.role == "admin"` (returning `403` for customer tokens).
- **Rate Limiting:** `Flask-Limiter` protects `/api/auth/*` and `/api/payments/*` (`initialize` and `verify`) against brute-force and abuse.
- **Upload Validation:** `/api/admin/uploads/presign` restricts `contentType` to `image/jpeg`, `image/png`, and `image/webp`.

---

## 🔒 Paystack Security Architecture

- `PAYSTACK_SECRET_KEY` is stored **only** on the backend (never in the mobile app).
- All amounts are computed server-side from the `Order` record and converted to **kobo** (`order.total * 100`).
- Payment confirmation requires independent server verification (`GET /transaction/verify/{reference}`) or a valid `x-paystack-signature` HMAC-SHA512 webhook, with idempotency checks (`order.payment_status != "paid"`).

---

## 🚀 Local Development

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python seed.py
python run.py
```

### Environment Variables (`.env` / Render)

| Variable | Required | Description |
| :--- | :--- | :--- |
| `FLASK_ENV` | Yes | `development` or `production` |
| `SECRET_KEY` | Prod | Flask session/signing secret |
| `JWT_SECRET_KEY` | Prod | JWT signing secret |
| `DATABASE_URL` | Prod | PostgreSQL connection string |
| `PAYSTACK_SECRET_KEY` | Yes | Paystack `sk_test_...` or `sk_live_...` key |
| `ADMIN_EMAIL` | Optional | Bootstraps initial admin account on startup |
| `ADMIN_PASSWORD` | Optional | Password for bootstrapped admin (min 6 chars) |
| `ALLOWED_ORIGINS` | Prod | Comma-separated CORS origins (e.g. GitHub Pages URL) |
| `S3_BUCKET_NAME` | Optional | AWS S3 bucket for admin presigned image uploads |

### Running Automated Tests

```powershell
cd backend
pytest -v
```


## Documentation

Full ecosystem documentation, architecture diagrams, API reference, and deployment/operations runbook live in [`docs/`](./docs/README.md):

- [Docs Index](./docs/README.md)
- [Ecosystem Architecture & Diagrams](./docs/ECOSYSTEM.md)
- [API Reference](./docs/API_REFERENCE.md)
- [Deployment & Operations Runbook](./docs/DEPLOYMENT_AND_RUNBOOK.md)

## Shoply Ecosystem
- **Customer App (React Native / Expo):** [uchekingsley/shoply](https://github.com/uchekingsley/shoply)
- **Rider App (React Native / Expo, Feature-Based):** [uchekingsley/shoply-rider](https://github.com/uchekingsley/shoply-rider)
- **Backend API (Flask / PostgreSQL):** [uchekingsley/shoply-api](https://github.com/uchekingsley/shoply-api) — Live: `https://shoply-api-7wre.onrender.com`
- **Admin Dashboard (React / Vite):** [uchekingsley/shoply-admin](https://github.com/uchekingsley/shoply-admin) — Live: `https://uchekingsley.github.io/shoply-admin/`
