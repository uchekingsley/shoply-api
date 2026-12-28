# Shoply API Reference

Generated directly from the Flask blueprints registered in `app/__init__.py` and the route files under `app/features/`.

- **Production Base URL:** `https://shoply-api-7wre.onrender.com`
- **Authentication:** `Authorization: Bearer <accessToken>` (JWT issued on register/login, 7-day expiry).
- **Error Format:** JSON object `{ "error": "<message>" }`.

## Common Error Status Codes

| Status | Meaning | Where It Occurs |
| :---: | :--- | :--- |
| `400` | Bad Request | Validation errors, invalid state transitions, wrong delivery PIN, invalid promo code, missing required fields. |
| `401` | Unauthorized | Missing, invalid, or expired JWT; invalid login credentials; invalid Paystack `x-paystack-signature` HMAC. |
| `402` | Payment Required | `GET /api/payments/verify/<ref>` when Paystack transaction is not successful or amount/currency mismatches. |
| `403` | Forbidden | Valid JWT without required role (`admin` or `rider`), unapproved rider going online, or non-purchaser reviewing a product. |
| `404` | Not Found | Unknown route, order, product, variation, address, cart item, notification, rider profile, or delivery assignment. |
| `405` | Method Not Allowed | HTTP method not registered for the matched path (Flask default). |
| `409` | Conflict | Duplicate email/phone on register/update/staff create, out-of-stock/unavailable variation at checkout, or assigning a rider to an order that already has an active assignment. |
| `423` | Locked | Delivery PIN locked after `5` failed attempts (`POST /api/rider/deliveries/<id>/complete`). |
| `429` | Too Many Requests | Rate limit exceeded via `Flask-Limiter` (see endpoint limits below). |
| `500` | Internal Server Error | Unhandled server error, or missing `PAYSTACK_SECRET_KEY` / `S3_BUCKET_NAME` / `boto3`. |
| `502` | Bad Gateway | Upstream Paystack API unreachable during payment init/verify, bank resolution, recipient creation, or transfer initiation. |
| `503` | Service Unavailable | Supabase Storage not configured (`SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY`) on `POST /api/rider/uploads/sign`. |

---

## System & Health

Source: `app/__init__.py`, `app/features/system/health.py`, `app/features/system/docs.py`

| Method | Path | Auth | Notes / Response |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Public | Service status: `{ service, status, health, docs }`. |
| `GET` | `/api/health` | Public | `{ status: "ok", service: "shoply-api", currency: "NGN", market: "Nigeria" }`. |
| `GET` | `/api/docs` | Public | Interactive Swagger UI HTML. |
| `GET` | `/api/openapi.json` | Public | OpenAPI 3.0.3 specification JSON. |

---

## Auth (`/api/auth`)

Source: `app/features/auth/routes.py`

| Method | Path | Auth | Rate Limit | Request / Response Fields |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/register` | Public | `10/min` | Body: `firstName`, `lastName` (or `fullName`), `email` and/or `phoneNumber`, `password` (min 6). Returns `201`: `{ accessToken, user }`. Errors: `400`, `409`. |
| `POST` | `/api/auth/login` | Public | `10/min` | Body: `identifier` (or `email` / `phoneNumber`), `password`. Returns `200`: `{ accessToken, user }`. Errors: `400`, `401`. |
| `GET` | `/api/auth/me` | JWT | — | Returns `200`: `{ user }`. Errors: `401`, `404`. |
| `PATCH` | `/api/auth/me` | JWT | — | Body (optional): `firstName`, `lastName`, `fullName`, `email`, `phoneNumber`. Returns `200`: `{ user }`. Errors: `400`, `404`, `409`. |
| `POST` | `/api/auth/forgot-password` | Public | `5/min` | Body: `identifier`. Generates 6-digit code (15-min TTL, in-memory) and dispatches via Resend/Termii if configured. Returns `200`: `{ message }`. |
| `POST` | `/api/auth/verify-reset-code` | Public | `10/min` | Body: `identifier`, `code`. Returns `200`: `{ valid: true }`. Errors: `400`. |
| `POST` | `/api/auth/reset-password` | Public | `5/min` | Body: `identifier`, `code`, `newPassword` (min 6). Returns `200`: `{ message }`. Errors: `400`. |
| `POST` | `/api/auth/change-password` | JWT | `5/min` | Body: `currentPassword`, `newPassword` (min 6). Returns `200`: `{ message }`. Errors: `400`, `404`. |

---

## Addresses (`/api/addresses`)

Source: `app/features/addresses/routes.py`

| Method | Path | Auth | Request / Response Fields |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/addresses` | JWT | Returns `200`: `{ addresses }` ordered with default first. |
| `POST` | `/api/addresses` | JWT | Required: `fullName`, `phoneNumber`, `state`, `cityOrLGA`, `streetAddress`. Optional: `buildingDetails`, `landmark`, `isDefault`. First address is automatically default. Returns `201`: `{ address }`. |
| `PATCH` | `/api/addresses/<address_id>/default` | JWT | Marks address as default. Returns `200`: `{ address }`. Errors: `404`. |
| `DELETE` | `/api/addresses/<address_id>` | JWT | Deletes address (promotes another if default). Returns `200`: `{ deleted: true, id }`. Errors: `404`. |

---

## Catalog (`/api`)

Source: `app/features/catalog/routes.py`

| Method | Path | Auth | Query / Body & Response |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/banners` | Public | Active DB banners ordered by `sort_order`. Returns `200`: `{ banners }`. *(Note: a second static `/banners` handler exists later in the file, but Flask serves the first DB-backed route.)* |
| `GET` | `/api/categories` | Public | Returns `200`: `{ categories }` sorted by name. |
| `GET` | `/api/products` | Public | Query: `category`, `q`, `sort` (`popular`, `price_low`, `price_high`, `rating`), `flash_deal=true`, `best_seller=true`, `page` (default `1`), `limit` (default `20`, max `100`). Returns `200`: `{ products, pagination }`. |
| `GET` | `/api/products/<product_id>` | Public | Matches `id` or `slug`. Returns `200`: `{ product }`. Errors: `404`. |
| `GET` | `/api/products/<product_id>/similar` | Public | Matches `id` or `slug`. Up to 6 same-category + top-rated fallback products. Returns `200`: `{ products }`. Errors: `404`. |
| `GET` | `/api/products/<product_id>/reviews` | Public | Returns `200`: `{ reviews }` newest first. |
| `POST` | `/api/products/<product_id>/reviews` | JWT | Verified purchasers only (`403` otherwise). Body: `rating` (int `1`–`5`), `comment` (min 5 chars). Recomputes product rating & count. Returns `201`: `{ review }`. |

---

## Cart (`/api/cart`)

Source: `app/features/cart/routes.py`

| Method | Path | Auth | Request / Response Fields |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/cart` | JWT | Returns `200`: `{ items }` with live product/variation prices and `subtotal`. |
| `POST` | `/api/cart/merge` | JWT | Body: `{ items: [{ productId, variationId?, quantity }] }`. Caps to stock & skips unavailable items. Returns `200`: `{ items, warnings }`. |
| `PATCH` | `/api/cart/<item_id>` | JWT | Body: `{ quantity }` (integer; `<= 0` deletes item). Returns `200`: `{ item }` or `{ deleted: true, id }`. Errors: `400`, `404`. |
| `DELETE` | `/api/cart/<item_id>` | JWT | Returns `200`: `{ deleted: true, id }`. Errors: `404`. |
| `POST` | `/api/cart/validate-promo` | Public | Body: `code`, `subtotal`. Auto-seeds defaults (`SHOPLY10`, `NAIJA5000`, `FREESHIP`) if `promo_codes` table is empty. Returns `200` (valid) or `400` (invalid): `{ valid, code, discountAmount, message }`. |

---

## Orders (`/api/orders`)

Source: `app/features/orders/routes.py`

| Method | Path | Auth | Request / Response Fields |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/orders` | JWT | Expires stale unpaid non-COD orders (>30 min). Query: `page` (default `1`), `limit` (default `20`, max `50`). Returns `200`: `{ orders, pagination }`. |
| `GET` | `/api/orders/<order_id>` | JWT | Returns `200`: `{ order }`. Errors: `404`. |
| `GET` | `/api/orders/<order_id>/tracking` | JWT | Returns `200`: `{ orderId, orderStatus, timelineStep, delivery, rider }`. Includes `deliveryPin` when assignment status is `assigned`, `accepted`, `picked_up`, or `in_transit`. Errors: `404`. |
| `POST` | `/api/orders` | JWT | Body: `items` (`[{ productId, variationId?, quantity }]`), `addressId`, `paymentMethod` (`card`, `transfer`, `cod`), optional `promoCode`. Recomputes totals & delivery fee (`₦2,500` Lagos, `₦3,500` Abuja, `₦4,500` other), deducts variation stock atomically, clears DB cart. Returns `201`: `{ order }`. Errors: `400`, `404`, `409`. |
| `PATCH` | `/api/orders/<order_id>/cancel` | JWT | Only `Processing` orders. Restores variation stock. Returns `200`: `{ order }`. Errors: `400`, `404`. |
| `POST` | `/api/orders/<order_id>/return` | JWT | Only `Delivered` orders. Sets status to `Return Requested`. Returns `200`: `{ order }`. Errors: `400`, `404`. |

---

## Payments (`/api/payments`)

Source: `app/features/payments/routes.py`

| Method | Path | Auth | Rate Limit | Request / Response Fields |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/payments/initialize` | JWT | `10/min` | Body: `orderId`, optional `callbackUrl`. Initializes Paystack tx in kobo (`order.total * 100`). Returns `200`: `{ authorizationUrl, reference, orderId }`. Errors: `400`, `404`, `500`, `502`. |
| `GET` | `/api/payments/verify/<reference>` | JWT | `20/min` | Server-to-server Paystack verify checking `status == "success"`, `currency == "NGN"`, exact kobo amount. Returns `200`: `{ verified: true, order }`. Errors: `402`, `404`, `500`, `502`. |
| `POST` | `/api/payments/webhook` | HMAC-SHA512 (`x-paystack-signature`) | — | Idempotently handles `charge.success` (marks order paid), `transfer.success` (completes rider payout), and `transfer.failed` / `transfer.reversed` (marks payout failed/reversed and refunds rider wallet). Returns `200`: `{ received: true }`. Errors: `401`, `500`. |

---

## Wishlist (`/api/wishlist`)

Source: `app/features/wishlist/routes.py`

| Method | Path | Auth | Response Fields |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/wishlist` | JWT | Returns `200`: `{ products }` newest first. |
| `POST` | `/api/wishlist/<product_id>` | JWT | Returns `201`: `{ saved: true, productId }`. Errors: `404`. |
| `DELETE` | `/api/wishlist/<product_id>` | JWT | Returns `200`: `{ removed: true, productId }`. |

---

## Notifications (`/api/notifications`)

Source: `app/features/notifications/routes.py`

| Method | Path | Auth | Response Fields |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/notifications` | JWT | Returns up to 50 newest notifications: `{ notifications, unreadCount }`. |
| `PATCH` | `/api/notifications/<notif_id>/read` | JWT | Marks one notification read. Returns `200`: `{ notification }`. Errors: `404`. |
| `PATCH` | `/api/notifications/read-all` | JWT | Marks all user notifications read. Returns `200`: `{ updated: true }`. |

---

## Rider (`/api/rider`)

Source: `app/features/rider/routes.py` (`@rider_required` requires JWT + `user.role == "rider"`, returning `403` otherwise)

| Method | Path | Auth | Rate Limit | Request / Response Fields |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/rider/register` | Public | `10/min` | Body: `firstName`, `lastName` (or `fullName`), `email` and/or `phoneNumber`, `password` (min 6), optional `vehicleType` (`motorcycle`, `bicycle`, `car`, `van`), `plateNumber`, `vehicleModel`, `city`, `emergencyContact`. Returns `201`: `{ accessToken, user, riderProfile }`. Errors: `400`, `409`. |
| `GET` | `/api/rider/me` | Rider | — | Returns `200`: `{ user, riderProfile }`. |
| `GET` | `/api/rider/stats` | Rider | — | DB-aggregated rider metrics. Returns `200`: `{ completedDeliveries, activeDeliveries, totalEarnings, walletBalance }`. |
| `PATCH` | `/api/rider/availability` | Rider | — | Body: `{ isOnline: bool }`. Only `approved` riders can go online (`403` otherwise). Returns `200`: `{ riderProfile }`. |
| `PATCH` | `/api/rider/location` | Rider | — | Body: `{ lat, lng }` (finite `-90..90`, `-180..180`). Returns `200`: `{ riderProfile }`. |
| `POST` | `/api/rider/device-token` | Rider | — | Body: `{ expoPushToken }` (max 200 chars). Returns `200`: `{ message, expoPushToken }`. |
| `POST` | `/api/rider/uploads/sign` | Rider | `20/min` | Body: `purpose` (`kyc` \| `pod`), `docType`, `contentType` (`image/jpeg`, `image/png`, `image/webp`). Returns `200`: `{ bucket, path, uploadUrl, token, contentType }`. Errors: `400`, `503`. |
| `PATCH` | `/api/rider/kyc` | Rider | — | Body (at least one): `idDocumentPath`, `driversLicensePath`, `vehicleInsurancePath`, `selfiePath` (must be owned `<user_id>/...`). Resets status to `pending` and sets rider offline. Returns `200`: `{ riderProfile }`. |
| `PATCH` | `/api/rider/vehicle` | Rider | — | Body: optional `vehicleType`, `plateNumber`, `vehicleModel`, `city`, `emergencyContact`. Returns `200`: `{ riderProfile }`. |
| `GET` | `/api/rider/deliveries` | Rider | — | Up to 50 newest assignments (PIN omitted; includes `pickupName` & `pickupAddress`). Returns `200`: `{ deliveries }`. |
| `GET` | `/api/rider/deliveries/<delivery_id>` | Rider | — | Single assignment (PIN omitted; includes `pickupName` & `pickupAddress`). Returns `200`: `{ delivery }`. Errors: `404`. |
| `POST` | `/api/rider/deliveries/<delivery_id>/accept` | Rider | — | Only `assigned` and non-expired offers. Returns `200`: `{ delivery }`. Errors: `400`, `404`. |
| `POST` | `/api/rider/deliveries/<delivery_id>/reject` | Rider | — | Only `assigned` offers. Returns `200`: `{ delivery }`. Errors: `400`, `404`. |
| `PATCH` | `/api/rider/deliveries/<delivery_id>/status` | Rider | — | Body: `{ status: "picked_up" | "in_transit" }`. Syncs order status (`Shipped` / `In Transit`). Returns `200`: `{ delivery }`. Errors: `400`, `404`. |
| `POST` | `/api/rider/deliveries/<delivery_id>/complete` | Rider | `10/min` | Body: `pin`, optional `podPhotoPath` (must be owned `<user_id>/...`). Only from `picked_up`/`in_transit`. Max `5` failed attempts (`423` Locked). Credits rider wallet. Returns `200`: `{ delivery }`. Errors: `400`, `404`, `423`. |
| `POST` | `/api/rider/deliveries/<delivery_id>/issue` | Rider | — | Body: `{ note }`. Not allowed on `delivered`/`rejected`. Sets status `issue_reported`. Returns `200`: `{ delivery }`. Errors: `400`, `404`. |
| `GET` | `/api/rider/wallet` | Rider | — | Returns `200`: `{ walletBalance, totalEarnings, transactions, payouts }`. |
| `GET` | `/api/rider/banks/list` | Rider | — | Nigerian bank list from Paystack (or built-in fallback if key unset). Returns `200`: `{ banks }`. |
| `GET` | `/api/rider/banks/resolve` | Rider | — | Query: `bankCode`, `accountNumber` (10 digits). Resolves account holder name before saving. Returns `200`: `{ accountName, bankCode, accountNumber }`. Errors: `400`. |
| `GET` | `/api/rider/banks` | Rider | — | Rider's saved bank accounts. Returns `200`: `{ bankAccounts }`. |
| `POST` | `/api/rider/banks` | Rider | — | Body: `bankCode`, `bankName`, `accountNumber` (10 digits), optional `accountName`. Resolves & creates Paystack recipient when configured. Returns `201`: `{ bankAccount }`. Errors: `400`, `502`. |
| `PATCH` | `/api/rider/banks/<bank_id>/default` | Rider | — | Sets target bank account as the rider's default (unsets others). Returns `200`: `{ bankAccount }`. Errors: `404`. |
| `DELETE` | `/api/rider/banks/<bank_id>` | Rider | — | Deletes rider-owned bank account (promotes next newest if deleting default). Returns `200`: `{ deleted: true, id }`. Errors: `404`. |
| `POST` | `/api/rider/withdrawals` | Rider | `5/min` | Header: `Idempotency-Key` (or body `idempotencyKey`). Body: `amount` (int `>= 500`, `<= walletBalance`), `bankAccountId`. Returns `201` (or `200` on idempotent replay): `{ payout, walletBalance, transaction? }`. Errors: `400`, `404`, `502`. |
| `GET` | `/api/rider/support-tickets` | Rider | — | Up to 50 newest tickets. Returns `200`: `{ tickets }`. |
| `POST` | `/api/rider/support-tickets` | Rider | — | Body: `subject`, `message`, optional `deliveryId`. Returns `201`: `{ ticket }`. |

---

## Admin (`/api/admin`)

Source: `app/features/admin/routes.py` (`@admin_required` requires JWT + `user.role == "admin"`, returning `403` otherwise)

| Method | Path | Request / Response Fields |
| :--- | :--- | :--- |
| `GET` | `/api/admin/analytics` | Returns `200`: `{ totalRevenue, totalOrders, ordersByStatus, lowStockCount }` (low stock = variation stock `<= 5`). |
| `GET` | `/api/admin/orders` | Expires stale orders, returns up to 100 newest: `{ orders }`. |
| `PATCH` | `/api/admin/orders/<order_id>/status` | Body: `{ status }` (`Processing`, `Shipped`, `In Transit`, `Delivered`, `Return Requested`, `Cancelled`). Notifies customer & logs audit. Returns `200`: `{ order }`. |
| `POST` | `/api/admin/orders/expire-stale` | Triggers 30-min stale unpaid order expiration. Returns `200`: `{ expiredCount }`. |
| `POST` | `/api/admin/orders/<order_id>/assign-rider` | Body: `riderId`, optional `riderFee` (default `1500`). Requires approved rider & no active assignment (`409`). Generates 4-digit PIN, creates DB notifications for customer & rider, and pushes rider. Returns `201`: `{ delivery (with deliveryPin), riderOnline }`. |
| `POST` | `/api/admin/products` | Required: `name`, `categoryId`, `price`. Optional: `id`, `slug`, `originalPrice`, `description`, `images`, `brand`, `specifications`. Returns `201`: `{ product }`. |
| `PATCH` | `/api/admin/products/<product_id>` | Optional: `name`, `price`, `originalPrice`, `description`, `images`, `brand`. Returns `200`: `{ product }`. |
| `DELETE` | `/api/admin/products/<product_id>` | Logs audit & deletes product. Returns `200`: `{ deleted: true, id }`. |
| `PATCH` | `/api/admin/products/<product_id>/stock` | Body: `variationId`, `stock` (non-negative). Returns `200`: `{ variationId, stock }`. |
| `GET` | `/api/admin/categories` | Returns `200`: `{ categories }`. |
| `POST` | `/api/admin/categories` | Required: `name`. Optional: `id`, `slug`, `iconName`, `image`. Returns `201`: `{ category }`. |
| `GET` | `/api/admin/promos` | Returns `200`: `{ promos }`. |
| `POST` | `/api/admin/promos` | Upserts promo. Required: `code`, `discountType` (`percent` \| `fixed`), `discountValue` (> 0). Optional: `minSubtotal`, `maxUses`, `isActive`. Returns `201`: `{ promo }`. |
| `GET` | `/api/admin/banners` | Returns `200`: `{ banners }` ordered by `sort_order`. |
| `POST` | `/api/admin/banners` | Required: `title`, `imageUrl`. Optional: `id`, `subtitle`, `badge`, `targetRoute`, `isActive`, `sortOrder`. Returns `201`: `{ banner }`. |
| `PATCH` | `/api/admin/banners/<banner_id>` | Optional banner fields. Returns `200`: `{ banner }`. |
| `DELETE` | `/api/admin/banners/<banner_id>` | Returns `200`: `{ deleted: true, id }`. |
| `GET` | `/api/admin/customers` | Up to 100 newest users. Returns `200`: `{ customers }`. |
| `GET` | `/api/admin/staff` | Lists `role == "admin"` accounts. Returns `200`: `{ staff }`. |
| `POST` | `/api/admin/staff` | Required: `firstName`+`lastName` (or `fullName`), `email`, `password` (min 6). Returns `201`: `{ admin }`. Errors: `400`, `409`. |
| `GET` | `/api/admin/audit-logs` | Up to 100 newest audit logs. Returns `200`: `{ auditLogs }`. |
| `GET` | `/api/admin/riders` | Lists all `RiderProfile` records. Returns `200`: `{ riders }`. |
| `PATCH` | `/api/admin/riders/<user_id>/verification` | Body: `status` (`approved`, `rejected`, `suspended`, `pending`), `rejectionReason` (required for `rejected`/`suspended`). Creates DB notification & sends Expo push. Returns `200`: `{ riderProfile }`. |
| `GET` | `/api/admin/riders/<user_id>/documents` | Signed Supabase read URLs (1 hr) for private `rider-kyc` docs. Returns `200`: `{ documents }`. |
| `GET` | `/api/admin/deliveries` | Optional query: `status`. Up to 100 newest with `deliveryPin`, `riderName`, `riderPhone`. Returns `200`: `{ deliveries }`. |
| `GET` | `/api/admin/deliveries/<delivery_id>/pod` | Signed Supabase read URL (1 hr) for `delivery-pod` photo. Returns `200`: `{ podPhotoUrl }`. |
| `POST` | `/api/admin/deliveries/<delivery_id>/reassign` | Body: `riderId`, optional `riderFee`. Marks previous assignment `rejected`, creates new assignment with new 4-digit PIN, creates DB notifications for customer & new rider, and pushes new rider. Returns `201`: `{ delivery }`. |
| `GET` | `/api/admin/rider-payouts` | Up to 100 newest payouts with `riderName`, `riderEmail`. Returns `200`: `{ payouts }`. |
| `POST` | `/api/admin/uploads/presign` | Body: optional `filename`, `contentType` (`image/jpeg`, `image/png`, `image/webp`). Requires `S3_BUCKET_NAME` and `boto3`. Returns `200`: `{ uploadUrl, publicUrl, key }`. Errors: `400`, `500`. |
