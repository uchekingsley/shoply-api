# Shoply Ecosystem Architecture

All four Shoply repositories communicate through a single REST API hosted at:

- **Production API Base URL:** `https://shoply-api-7wre.onrender.com/api`
- **Admin Dashboard:** `https://uchekingsley.github.io/shoply-admin/`

Every client authenticates with a Bearer JWT issued by `shoply-api` (`Flask-JWT-Extended`, 7-day expiry via `Config.JWT_ACCESS_TOKEN_EXPIRES`). Role-based access control distinguishes `customer`, `rider`, and `admin` roles on the `users` table.

---

## System Architecture

```mermaid
flowchart LR
    Customer["shoply\n(Customer App - Expo)"]
    Rider["shoply-rider\n(Rider App - Expo)"]
    Admin["shoply-admin\n(Admin Web - React/Vite)"]
    API["shoply-api\n(Flask 3 + Gunicorn on Render)\n/api"]
    DB[("PostgreSQL (prod)\nSQLite (local dev)")]
    Paystack["Paystack API\n(Checkout & Transfers)"]
    Supabase["Supabase Storage\n(rider-kyc & delivery-pod)"]
    S3["AWS S3\n(Optional Admin Product Uploads)"]
    ExpoPush["Expo Push API"]
    OTP["Resend (Email) /\nTermii (SMS)"]

    Customer -->|"HTTPS + JWT (customer)"| API
    Rider -->|"HTTPS + JWT (rider)"| API
    Admin -->|"HTTPS + JWT (admin)\nCORS via ALLOWED_ORIGINS"| API

    API --> DB
    API -->|"Initialize / Verify /\nHMAC Webhook"| Paystack
    API -->|"Signed Upload & Read URLs"| Supabase
    API -->|"Presigned PUT URLs"| S3
    API -->|"Rider Assignment &\nKYC Push Alerts"| ExpoPush
    API -->|"6-digit Password Reset OTP"| OTP
```

---

## Order Lifecycle & 4-Digit Delivery PIN Flow

When an admin assigns an approved rider to an order, `shoply-api` generates a random 4-digit `delivery_pin` (valid until completion, with a 10-minute assignment offer expiry `expires_at` and a maximum of `5` failed PIN attempts before HTTP `423 Locked`).

```mermaid
sequenceDiagram
    actor C as Customer (shoply)
    participant API as shoply-api
    actor A as Admin (shoply-admin)
    actor R as Rider (shoply-rider)
    participant P as Paystack

    C->>API: POST /api/orders (items, addressId, paymentMethod, promoCode)
    API-->>C: 201 Created (status: "Processing", timelineStep: 1)

    opt paymentMethod is "card" or "transfer"
        C->>API: POST /api/payments/initialize (orderId)
        API->>P: Initialize transaction (amount = total * 100 kobo)
        P-->>API: authorization_url
        API-->>C: authorizationUrl + reference
        C->>P: Complete payment
        P->>API: POST /api/payments/webhook (charge.success, HMAC-SHA512)
        C->>API: GET /api/payments/verify/{reference}
        API-->>C: verified: true, paymentStatus: "paid"
    end

    A->>API: POST /api/admin/orders/{orderId}/assign-rider (riderId, riderFee)
    API-->>A: 201 Created (delivery + 4-digit deliveryPin)
    API-->>C: In-app notification with 4-digit delivery PIN
    API-->>R: Expo push notification ("New Delivery Assignment")

    R->>API: POST /api/rider/deliveries/{deliveryId}/accept
    R->>API: PATCH /api/rider/deliveries/{deliveryId}/status {"status": "picked_up"}
    Note over API: Order -> "Shipped" (timelineStep: 2)
    R->>API: PATCH /api/rider/deliveries/{deliveryId}/status {"status": "in_transit"}
    Note over API: Order -> "In Transit" (timelineStep: 3)

    C->>API: GET /api/orders/{orderId}/tracking
    API-->>C: Live rider GPS, vehicle info, deliveryPin

    C-->>R: Customer shares 4-digit PIN upon arrival
    R->>API: POST /api/rider/deliveries/{deliveryId}/complete (pin, optional podPhotoPath)
    alt Valid PIN
        Note over API: Delivery -> "delivered"<br/>Order -> "Delivered" (timelineStep: 4)<br/>Rider wallet credited (+rider_fee)
        API-->>R: 200 OK
    else Invalid PIN
        Note over API: pin_attempts += 1 (max 5 -> 423 Locked)
        API-->>R: 400 Bad Request / 423 Locked
    end
```

---

## Connecting Clients Locally

`run.py` starts Flask on `host="0.0.0.0", port=5000` so emulators, web browsers, and physical phones on the same Wi-Fi can reach it.

| Client Environment | Local API Base URL | Notes |
| :--- | :--- | :--- |
| **Web browser / iOS Simulator (same machine)** | `http://localhost:5000/api` | Direct loopback to the Flask dev server. |
| **Android Emulator** | `http://10.0.2.2:5000/api` | `10.0.2.2` maps to the host machine's `localhost`. |
| **Physical phone (Expo Go / Dev Build)** | `http://<YOUR_LAN_IP>:5000/api` | Use your computer's local Wi-Fi IPv4 (e.g. `192.168.1.42`); ensure port `5000` is allowed through the firewall. |
| **Admin Dashboard (`shoply-admin` Vite dev)** | `http://localhost:5000/api` | Vite runs on `http://localhost:5173` by default (included in default `ALLOWED_ORIGINS`). |

### CORS (`ALLOWED_ORIGINS`)

In `app/__init__.py`, CORS is enabled on `/api/*` using the comma-separated `ALLOWED_ORIGINS` environment variable. When unset, it defaults to:

```text
https://uchekingsley.github.io,http://localhost:5173,http://localhost:8081,http://localhost:19006
```

If you run a web client on a different origin or port, add that exact origin (scheme + host + port, no trailing slash) to `ALLOWED_ORIGINS`.

---

## Shared Order Statuses

The backend uses the following status strings on `Order.status` across customer, rider, and admin clients:

| Status | `timelineStep` | How It Is Set | Notes |
| :--- | :---: | :--- | :--- |
| `Processing` | `1` | Default on `POST /api/orders` | Unpaid non-COD orders older than 30 minutes are auto-cancelled by `expire_stale_pending_orders()` (restoring variation stock). Customers can cancel `Processing` orders via `PATCH /api/orders/<id>/cancel`. |
| `Shipped` | `2` | Rider sets `picked_up`, or admin `PATCH /api/admin/orders/<id>/status` | Sends an in-app customer notification. |
| `In Transit` | `3` | Rider sets `in_transit`, or admin `PATCH /api/admin/orders/<id>/status` | Customer tracking shows live rider GPS and delivery PIN. |
| `Delivered` | `4` | Rider `POST /api/rider/deliveries/<id>/complete` with valid PIN, or admin status update | Credits `rider_fee` to rider `wallet_balance` and `total_earnings`. Eligible for customer return requests. |
| `Return Requested` | Unchanged (`4`) | Customer `POST /api/orders/<id>/return` (only allowed when `status == "Delivered"`) | Note: `Return Requested` is not currently listed in admin `STATUS_TO_STEP` (`Processing`, `Shipped`, `In Transit`, `Delivered`, `Cancelled`). |
| `Cancelled` | `1` | Customer `PATCH /api/orders/<id>/cancel`, stale order expiry, or admin status update | Customer cancel and stale expiry restore variation stock. |

### Rider Delivery Assignment Statuses (`DeliveryAssignment.status`)

`assigned` → `accepted` → `picked_up` → `in_transit` → `delivered`  
Side/terminal states: `rejected` (rider rejects offer or admin reassigns), `issue_reported` (rider reports an issue with a note).

### Interstate / Park Dispatch Note

> **Current Limitation:** Interstate or motor-park dispatch (e.g., waybill tracking, park terminals, or inter-state courier handoff records) **does not yet have a dedicated database model or API endpoints**. Delivery fees currently vary by state (`₦2,500` Lagos, `₦3,500` Abuja, `₦4,500` other states via `calculate_nigeria_delivery_fee()`), and `Order.to_dict()` returns a static `courierHub` string (`"Shoply Express • Ikeja Dispatch Hub"`).

---

## Shared Validation Rules

These rules are enforced server-side and should be mirrored in client forms for fast feedback:

- **Nigerian Phone Numbers (`PHONE_REGEX`):** `^(\+?234|0)[789][01]\d{8}$`
  - Normalized by `normalize_nigeria_phone()`: strips spaces and hyphens, converts `0XXXXXXXXXX` (11 digits) or `234XXXXXXXXXX` (13 digits) to `+234XXXXXXXXXX`.
- **Email (`EMAIL_REGEX`):** `^[^@\s]+@[^@\s]+\.[^@\s]+$` (lowercased and stripped).
- **Passwords:** Minimum `6` characters (registration, reset, change-password, admin staff creation, `create-admin` CLI).
- **Naira Amounts & Paystack:** Product prices, order totals, rider fees, and wallet balances are stored in **whole Naira (`NGN` integer)**. Paystack API calls convert amounts to **kobo (`amount * 100`)**.
- **Delivery PIN:** 4-digit code (`1000`–`9999`), locked after `5` failed attempts (`423 Locked`).
- **Delivery Offer Expiry:** Rider assignments expire `10` minutes after creation (`expires_at`).
- **Rider Vehicle Types:** `motorcycle`, `bicycle`, `car`, `van`.
- **Rider Verification Statuses:** `pending`, `approved`, `rejected`, `suspended`. Only `approved` riders can go online or be assigned orders. `rejectionReason` is required when setting `rejected` or `suspended`.
- **Rider Bank Accounts & Withdrawals:** Account number must be exactly `10` numeric digits. Minimum withdrawal is `₦500`. `Idempotency-Key` header (or `idempotencyKey` body field) is required on withdrawals.
- **Coordinates (Rider GPS):** Finite numbers with `-90 <= lat <= 90` and `-180 <= lng <= 180`.
- **Image Uploads:** Allowed `contentType` values are `image/jpeg`, `image/png`, `image/webp` (both Supabase `kyc`/`pod` uploads and S3 admin presigned uploads).
- **Rider Storage Paths:** `kyc` document paths and `podPhotoPath` must start with `<user_id>/` and must not contain `..`.
- **Product Reviews:** Verified purchasers only (`OrderItem` exists for the user and product), integer rating `1`–`5`, comment minimum `5` characters.
- **Payment Methods:** `card` (`Paystack Card / USSD`), `transfer` (`Instant Bank Transfer`), `cod` (`Cash on Delivery`).
