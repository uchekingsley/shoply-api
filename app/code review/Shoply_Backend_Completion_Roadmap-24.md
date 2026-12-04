# Shoply Backend Completion Roadmap

**Project:** Shoply single-vendor e-commerce\
**Customer app:** React Native (Expo)\
**Backend:** Python / Flask\
**Future admin dashboard:** React\
**Roadmap purpose:** Stabilise the existing customer experience and
backend, complete the business services, then prepare the API for the
admin dashboard.

------------------------------------------------------------------------

## 1. Overall implementation strategy

The Flask API should remain the single source of truth for Shoply. The
React Native customer app and the future React admin dashboard should
use the same backend, with access controlled by authentication and
roles.

Work in this order:

1.  Audit the current implementation and establish a reproducible
    baseline.
2.  Fix security, configuration and data-integrity risks.
3.  Complete existing customer-facing API functionality.
4.  Make checkout, orders, payments and inventory reliable.
5.  Add supporting services such as shipping, notifications and
    promotions.
6.  Add admin-specific API capabilities and permissions.
7.  Test the complete customer-to-fulfilment workflow.
8.  Prepare documentation and deployment before building the dashboard.

Do not rebuild working modules simply to match this document. Confirm
each item against the current code and tests first.

------------------------------------------------------------------------

## 2. Current baseline from the supplied project

The following is based on the supplied Flask source code and its
included code review. It is a code-level assessment, not a live test of
the deployed server.

### Existing modules/routes identified

-   Authentication
-   User profile
-   Password recovery
-   Product catalogue
-   Categories
-   Product search/filtering
-   Product variations
-   Cart retrieval and merge/add behaviour
-   Wishlist
-   Delivery addresses
-   Order creation and customer order operations
-   Paystack payment integration and verification/webhook handling
-   Product reviews
-   Promotional codes and homepage banners
-   Health endpoint

### Existing implementation gaps or risks identified in the included code review

-   Cart API does not yet provide complete server-side quantity update
    and item removal operations.
-   Stock reservation is not concurrency-safe; simultaneous orders may
    oversell stock.
-   Stock validation can be bypassed when a product variation is
    omitted, and products with variations need consistent variant
    selection.
-   Stock deducted for an order is not reliably released when payment
    fails, expires or the order is cancelled.
-   Re-initialising payment can overwrite an earlier reference and
    orphan a transaction that is later paid.
-   Cart/order payload validation can allow malformed input to produce
    server errors.
-   Unknown variation IDs may be treated as if no variation was
    selected.
-   Phone numbers are not consistently normalised between registration
    and login.
-   Login and registration need rate limiting.
-   Database migrations are handled manually; proper committed
    Flask-Migrate migrations are recommended.
-   Order IDs have a small random namespace and need stronger
    uniqueness.
-   Payment initialization needs to reject unsupported payment methods
    such as cash-on-delivery or bank transfer when using the online
    gateway flow.
-   PostgreSQL driver configuration needs verification against the
    installed psycopg version.
-   Production secret fallbacks must be removed; production should fail
    startup if required secrets are missing.
-   Product and order listings need pagination.
-   Dependencies should be pinned and production seed scripts must not
    be run.

These findings should be rechecked against the latest code before
implementation, because the project may have changed since the supplied
archive was created.

------------------------------------------------------------------------

# PHASE 1 --- Establish a baseline

## Step 1.1 --- Set up a safe working environment

-   [ ] Keep a backup or a clean Git commit of the current working
    version.
-   [ ] Create a dedicated development/staging environment.
-   [ ] Confirm local and staging database connection settings.
-   [ ] Confirm that secrets are not committed to source control.
-   [ ] Ensure the production database is never used for experiments or
    seed data.
-   [ ] Record the current API base URL and the app's configured API
    URL.

## Step 1.2 --- Inventory every existing endpoint

-   [ ] List every Flask route, HTTP method and blueprint.
-   [ ] Record whether authentication is required.
-   [ ] Record the expected request body and response format.
-   [ ] Record the database models each endpoint reads or changes.
-   [ ] Map each React Native screen/action to the API endpoint it
    calls.
-   [ ] Identify endpoints that exist in Flask but are not used by the
    mobile app.
-   [ ] Identify mobile app actions that have no matching backend
    endpoint.

**Deliverable:** An endpoint inventory and a mobile-app-to-backend
integration map.

## Step 1.3 --- Establish automated tests

-   [ ] Add or update tests for existing authentication flows.
-   [ ] Test product and category listing/detail endpoints.
-   [ ] Test cart retrieval and merge behaviour.
-   [ ] Test address creation and updates.
-   [ ] Test order creation and order history.
-   [ ] Test payment initialization, verification and webhook
    processing.
-   [ ] Test wishlist and review operations.
-   [ ] Test invalid payloads and unauthenticated requests.
-   [ ] Run the test suite before making changes and save the baseline
    results.

**Completion condition:** The current behaviour is documented and there
is a repeatable way to detect regressions.

------------------------------------------------------------------------

# PHASE 2 --- Fix security and deployment configuration

## Step 2.1 --- Fix database configuration

-   [ ] Confirm the SQLAlchemy database URL matches the installed
    PostgreSQL driver.
-   [ ] If using psycopg 3, configure the SQLAlchemy URL to use the
    psycopg 3 dialect/driver explicitly.
-   [ ] Confirm staging and production are connecting to PostgreSQL
    rather than silently falling back to SQLite.
-   [ ] Test database connection and persistence across application
    restarts.
-   [ ] Confirm connection pooling settings are suitable for the hosting
    environment.

## Step 2.2 --- Secure production configuration

-   [ ] Remove development JWT secret fallbacks from production.
-   [ ] Require `JWT_SECRET_KEY` and all payment/provider secrets at
    production startup.
-   [ ] Keep `.env` files and credentials out of Git.
-   [ ] Use separate secrets for development, staging and production.
-   [ ] Restrict CORS to trusted application/admin origins where
    applicable.
-   [ ] Set secure cookie/transport settings if cookies are used.
-   [ ] Ensure error responses do not expose stack traces, secrets or
    internal database details.

## Step 2.3 --- Authentication and authorisation

-   [ ] Hash passwords using a suitable password-hashing algorithm.
-   [ ] Validate access-token expiry and signature.
-   [ ] Implement refresh-token rotation/revocation if refresh tokens
    are used.
-   [ ] Add rate limiting to login, registration, password-reset and
    verification routes.
-   [ ] Normalise phone numbers before saving and comparing them.
-   [ ] Add role-based access control for customer, admin and any future
    staff roles.
-   [ ] Ensure customers can only access their own profile, addresses,
    cart, orders and reviews.
-   [ ] Ensure admin-only operations cannot be called by customer
    accounts.
-   [ ] Add account deactivation/deletion behaviour that respects order
    and transaction records.

## Step 2.4 --- Database migrations

-   [ ] Configure Flask-Migrate/Alembic.
-   [ ] Remove manual schema alteration from application startup.
-   [ ] Create and commit an initial migration that matches the current
    database schema.
-   [ ] Create migrations for every later schema change.
-   [ ] Test migrations against a disposable database.
-   [ ] Document the deployment migration command and rollback strategy.
-   [ ] Ensure multiple application workers do not race to alter the
    schema at startup.

**Completion condition:** Production configuration is secure, database
changes are versioned and the app starts against the intended database.

------------------------------------------------------------------------

# PHASE 3 --- Complete existing customer-facing API modules

## Step 3.1 --- Authentication and users

Review and complete the existing routes as needed:

  Method   Endpoint                         Purpose
  -------- -------------------------------- --------------------------------------
  POST     `/api/v1/auth/register`          Register a customer
  POST     `/api/v1/auth/login`             Authenticate a customer
  POST     `/api/v1/auth/logout`            End/revoke a session where supported
  POST     `/api/v1/auth/refresh`           Refresh access token where supported
  POST     `/api/v1/auth/forgot-password`   Start password recovery
  POST     `/api/v1/auth/reset-password`    Complete password reset
  GET      `/api/v1/auth/me`                Get authenticated identity
  GET      `/api/v1/users/me`               Get customer profile
  PATCH    `/api/v1/users/me`               Update customer profile
  DELETE   `/api/v1/users/me`               Request account deletion

-   [ ] Confirm actual existing paths before adding routes; do not
    create duplicates.
-   [ ] Validate all inputs and return consistent 4xx errors.
-   [ ] Confirm phone/email uniqueness rules.
-   [ ] Test token expiry and revoked-token behaviour.

## Step 3.2 --- Addresses

  Method   Endpoint                           Purpose
  -------- ---------------------------------- -------------------------------
  GET      `/api/v1/addresses`                List the customer's addresses
  POST     `/api/v1/addresses`                Add an address
  PATCH    `/api/v1/addresses/{id}`           Update an address
  DELETE   `/api/v1/addresses/{id}`           Delete an address
  PATCH    `/api/v1/addresses/{id}/default`   Set the default address

-   [ ] Verify address ownership on every operation.
-   [ ] Ensure only one default address exists per customer.
-   [ ] Preserve an order's delivery-address snapshot even if the saved
    address later changes.

## Step 3.3 --- Products and categories

  ------------------------------------------------------------------------------------
  Method                  Endpoint                             Purpose
  ----------------------- ------------------------------------ -----------------------
  GET                     `/api/v1/categories`                 List categories

  GET                     `/api/v1/categories/{id}`            Get category details

  GET                     `/api/v1/categories/{id}/products`   List products in a
                                                               category

  GET                     `/api/v1/products`                   List products

  GET                     `/api/v1/products/{id}`              Get product details

  GET                     `/api/v1/products/search`            Search products

  GET                     `/api/v1/products/featured`          Featured products

  GET                     `/api/v1/products/new-arrivals`      New arrivals

  GET                     `/api/v1/products/best-sellers`      Best sellers

  GET                     `/api/v1/products/{id}/related`      Related products
  ------------------------------------------------------------------------------------

-   [ ] Confirm all existing product fields and variation behaviour.
-   [ ] Add pagination to product and category-product lists.
-   [ ] Support validated filters and sorting through query parameters.
-   [ ] Return consistent product/variation availability information.
-   [ ] Do not expose unpublished, disabled or deleted products to
    customers.
-   [ ] Ensure product image URLs are stable and accessible.
-   [ ] Ensure base product price cannot be used to bypass a required
    variation price.

Example query:

`GET /api/v1/products?category=electronics&min_price=5000&max_price=50000&page=1&limit=20&sort=price_asc`

## Step 3.4 --- Cart

Complete the cart API. The code review specifically identified missing
quantity-update and item-removal behaviour.

  ---------------------------------------------------------------------------
  Method                  Endpoint                    Purpose
  ----------------------- --------------------------- -----------------------
  GET                     `/api/v1/cart`              Get the customer's cart

  POST                    `/api/v1/cart/items`        Add an item

  PATCH                   `/api/v1/cart/items/{id}`   Update item
                                                      quantity/selection

  DELETE                  `/api/v1/cart/items/{id}`   Remove an item

  DELETE                  `/api/v1/cart`              Clear the cart

  POST                    `/api/v1/cart/merge`        Merge guest cart after
                                                      sign-in, if guest carts
                                                      are supported
  ---------------------------------------------------------------------------

-   [ ] Validate product and variation IDs.
-   [ ] Reject non-numeric, zero, negative or unreasonable quantities.
-   [ ] Reject malformed payloads with clear 4xx responses.
-   [ ] Confirm the selected variation belongs to the selected product.
-   [ ] Recalculate prices and totals on the server.
-   [ ] Define how unavailable or out-of-stock items appear in the cart.
-   [ ] Test guest-to-account cart merging if that feature exists in the
    app.

## Step 3.5 --- Wishlist

  Method   Endpoint                                Purpose
  -------- --------------------------------------- ----------------
  GET      `/api/v1/wishlist`                      Get wishlist
  POST     `/api/v1/wishlist/items`                Add product
  DELETE   `/api/v1/wishlist/items/{product_id}`   Remove product

-   [ ] Prevent duplicate wishlist entries.
-   [ ] Verify product visibility and availability.
-   [ ] Confirm all wishlist operations are scoped to the authenticated
    customer.

## Step 3.6 --- Reviews and ratings

  Method   Endpoint                          Purpose
  -------- --------------------------------- ----------------------
  GET      `/api/v1/products/{id}/reviews`   List product reviews
  POST     `/api/v1/products/{id}/reviews`   Submit a review
  PATCH    `/api/v1/reviews/{id}`            Edit own review
  DELETE   `/api/v1/reviews/{id}`            Delete own review

-   [ ] Decide whether only verified purchasers can review.
-   [ ] Enforce one review per customer/order or product according to
    the chosen policy.
-   [ ] Validate rating range and review length.
-   [ ] Prevent customers from editing or deleting another customer's
    review.
-   [ ] Decide whether reviews require moderation before publication.

------------------------------------------------------------------------

# PHASE 4 --- Make checkout, orders and inventory reliable

This phase is a priority because errors here can cause lost revenue,
incorrect stock and disputes.

## Step 4.1 --- Inventory and stock rules

-   [ ] Decide whether stock is tracked at product level, variation
    level or both.
-   [ ] Require a variation whenever the product has variations.
-   [ ] Reject unknown variation IDs.
-   [ ] Validate stock for every order item.
-   [ ] Make stock reservation concurrency-safe using row locks or
    conditional database updates.
-   [ ] Ensure two simultaneous orders cannot buy the same final unit.
-   [ ] Record stock movements (sale, restock, adjustment, cancellation
    release).
-   [ ] Make stock deductions/releases idempotent so the same event
    cannot apply twice.
-   [ ] Define a reservation expiry period for unpaid online orders.
-   [ ] Add a scheduled/background process to expire unpaid orders and
    release stock.
-   [ ] Ensure cancellation releases stock only when appropriate and
    only once.

Suggested internal stock movement fields: product/variation, quantity
delta, reason, related order, actor, timestamp.

## Step 4.2 --- Checkout validation and summary

Suggested endpoints, if not already present:

  Method   Endpoint                      Purpose
  -------- ----------------------------- ---------------------------------
  POST     `/api/v1/checkout/validate`   Validate cart before checkout
  POST     `/api/v1/checkout/summary`    Return server-calculated totals

-   [ ] Confirm every cart item is still active and purchasable.
-   [ ] Recheck stock at checkout and again during order creation.
-   [ ] Recalculate product prices from the database.
-   [ ] Validate coupon eligibility.
-   [ ] Calculate delivery fee using the selected address/location.
-   [ ] Calculate applicable tax, if the business requires it.
-   [ ] Return a clear breakdown: subtotal, discount, delivery, tax and
    total.
-   [ ] Never accept a client-supplied total as authoritative.

## Step 4.3 --- Order creation and lifecycle

  --------------------------------------------------------------------------------
  Method                  Endpoint                         Purpose
  ----------------------- -------------------------------- -----------------------
  POST                    `/api/v1/orders`                 Create order

  GET                     `/api/v1/orders`                 List the customer's
                                                           orders

  GET                     `/api/v1/orders/{id}`            Get order details

  GET                     `/api/v1/orders/{id}/tracking`   Get order
                                                           status/tracking

  POST                    `/api/v1/orders/{id}/cancel`     Request cancellation

  POST                    `/api/v1/orders/{id}/return`     Request a return, if
                                                           returns are supported
  --------------------------------------------------------------------------------

-   [ ] Use a collision-resistant order identifier (UUID or sufficiently
    long random identifier) with a database uniqueness constraint.
-   [ ] Save an immutable snapshot of purchased item names, SKUs,
    variants, quantities and prices.
-   [ ] Save a snapshot of delivery address and delivery fee.
-   [ ] Store discount, tax and total values calculated by the backend.
-   [ ] Define allowed order status transitions.
-   [ ] Prevent invalid transitions (for example, delivered to
    processing).
-   [ ] Separate order status from payment status.
-   [ ] Add pagination to order history.
-   [ ] Ensure customers can only view/cancel their own eligible orders.
-   [ ] Define cancellation rules for unpaid, paid, processing and
    dispatched orders.

Suggested order statuses:

`pending_payment`, `confirmed`, `processing`, `shipped`,
`out_for_delivery`, `delivered`, `cancelled`, `return_requested`,
`returned`.

Suggested payment statuses:

`pending`, `processing`, `paid`, `failed`, `expired`,
`partially_refunded`, `refunded`.

Choose the actual status names once and use them consistently in the
database, API and app.

## Step 4.4 --- Payment lifecycle

  ---------------------------------------------------------------------------------------
  Method                  Endpoint                                Purpose
  ----------------------- --------------------------------------- -----------------------
  POST                    `/api/v1/payments/initialize`           Initialize supported
                                                                  online payment

  GET                     `/api/v1/payments/verify/{reference}`   Verify transaction

  GET                     `/api/v1/payments`                      List customer's payment
                                                                  history

  GET                     `/api/v1/payments/{id}`                 Get payment details

  POST                    `/api/v1/payments/webhooks/paystack`    Receive Paystack events
  ---------------------------------------------------------------------------------------

Add the Flutterwave webhook route only if Flutterwave is actually
integrated.

-   [ ] Restrict gateway initialization to supported online payment
    methods.
-   [ ] Validate order ownership and payable status before initializing
    payment.
-   [ ] Make initialization idempotent or track each payment attempt
    separately.
-   [ ] Never overwrite a valid payment reference in a way that
    disconnects a later successful payment.
-   [ ] Store gateway references and transaction states in durable
    database records.
-   [ ] Verify payment directly with the provider from the backend.
-   [ ] Verify webhook signatures using the provider's documented
    method.
-   [ ] Make webhook processing idempotent.
-   [ ] Match amount, currency, reference and order before marking an
    order paid.
-   [ ] Prevent a client callback alone from marking an order paid.
-   [ ] Handle delayed, duplicated, failed and out-of-order webhook
    events.
-   [ ] Define how unpaid orders expire and release reserved stock.
-   [ ] Keep an auditable record of every payment attempt.

## Step 4.5 --- Refunds and returns

Add these only after the payment and order lifecycle is reliable.

  Method   Endpoint                       Purpose
  -------- ------------------------------ --------------------------
  POST     `/api/v1/orders/{id}/return`   Customer requests return
  GET      `/api/v1/orders/{id}/return`   View return request
  GET      `/api/v1/refunds/{id}`         View refund status

Admin-only refund initiation/approval endpoints should be designed in
the admin API phase. Do not allow a customer to issue a gateway refund
directly.

-   [ ] Define return eligibility and time limits.
-   [ ] Define partial versus full refunds.
-   [ ] Verify refund amount against the original captured payment.
-   [ ] Store gateway refund reference and status.
-   [ ] Make refund processing idempotent.
-   [ ] Define when returned stock can be added back to sellable
    inventory.

------------------------------------------------------------------------

# PHASE 5 --- Add supporting commerce services

## Step 5.1 --- Shipping and delivery

Suggested endpoints:

  Method   Endpoint                         Purpose
  -------- -------------------------------- -------------------------------
  GET      `/api/v1/shipping/methods`       List available methods
  GET      `/api/v1/shipping/locations`     List supported locations
  POST     `/api/v1/shipping/calculate`     Calculate delivery fee
  GET      `/api/v1/orders/{id}/tracking`   Customer tracking information

-   [ ] Define serviceable locations.
-   [ ] Define delivery methods and fees.
-   [ ] Decide whether fees are flat, location-based, weight-based or
    distance-based.
-   [ ] Save the delivery method and fee snapshot on the order.
-   [ ] Define dispatch and delivery status updates.
-   [ ] Keep internal delivery notes separate from customer-visible
    tracking information.

## Step 5.2 --- Notifications

Suggested endpoints:

  Method   Endpoint                            Purpose
  -------- ----------------------------------- -----------------------------
  GET      `/api/v1/notifications`             List customer notifications
  PATCH    `/api/v1/notifications/{id}/read`   Mark one as read
  PATCH    `/api/v1/notifications/read-all`    Mark all as read
  POST     `/api/v1/devices/register`          Register push token
  DELETE   `/api/v1/devices/{id}`              Remove device token

-   [ ] Create a notification service that can be called by
    order/payment events.
-   [ ] Integrate Firebase Cloud Messaging if push notifications are
    required.
-   [ ] Store notification records so users can see them in-app.
-   [ ] Handle token refresh and multiple devices.
-   [ ] Avoid sending duplicate notifications for repeated webhook
    events.
-   [ ] Keep promotional notifications separate from essential
    transactional messages.

## Step 5.3 --- Promotions and coupons

Suggested endpoints:

  Method   Endpoint                     Purpose
  -------- ---------------------------- -------------------------------
  GET      `/api/v1/promotions`         List active promotions
  GET      `/api/v1/coupons`            List customer-visible coupons
  POST     `/api/v1/coupons/validate`   Validate a coupon
  GET      `/api/v1/banners`            Get active homepage banners

-   [ ] Define fixed-amount and percentage discounts if both are needed.
-   [ ] Define start/end dates, usage limits and per-customer limits.
-   [ ] Define minimum order value and eligible products/categories.
-   [ ] Validate coupons on the backend at checkout and order creation.
-   [ ] Prevent concurrent requests from exceeding coupon usage limits.
-   [ ] Store the applied discount snapshot on the order.
-   [ ] Expose only active, customer-visible promotions to the mobile
    app.

## Step 5.4 --- Customer support (optional)

Suggested endpoints:

  Method   Endpoint                                  Purpose
  -------- ----------------------------------------- -------------------------
  GET      `/api/v1/support/faqs`                    List FAQs
  POST     `/api/v1/support/tickets`                 Create support ticket
  GET      `/api/v1/support/tickets`                 List customer's tickets
  GET      `/api/v1/support/tickets/{id}`            Get ticket details
  POST     `/api/v1/support/tickets/{id}/messages`   Add a message

Implement this when the business has a process for receiving and
resolving support requests.

------------------------------------------------------------------------

# PHASE 6 --- Prepare backend capabilities for the admin dashboard

The future React dashboard should use the existing Flask backend. It
should not have a separate database or duplicate business rules.

## Step 6.1 --- Admin identity and permissions

-   [ ] Define admin and staff roles.
-   [ ] Add secure admin account creation/invitation; do not expose
    public admin registration.
-   [ ] Protect every admin route with authentication and
    role/permission checks.
-   [ ] Enforce permissions on the server, not only by hiding dashboard
    buttons.
-   [ ] Add audit logs for sensitive actions.
-   [ ] Consider separate permissions for product management, order
    fulfilment, refunds and reporting.

## Step 6.2 --- Product and category administration

Suggested endpoints:

  Method   Endpoint                          Purpose
  -------- --------------------------------- -----------------------------
  POST     `/api/v1/admin/products`          Create product
  PATCH    `/api/v1/admin/products/{id}`     Update product
  DELETE   `/api/v1/admin/products/{id}`     Archive/delete product
  POST     `/api/v1/admin/categories`        Create category
  PATCH    `/api/v1/admin/categories/{id}`   Update category
  DELETE   `/api/v1/admin/categories/{id}`   Archive/delete category
  POST     `/api/v1/admin/uploads`           Upload product/banner media

-   [ ] Support product status (draft, active, archived).
-   [ ] Support variations, SKU and variation-level stock.
-   [ ] Validate image type and size.
-   [ ] Use object storage or a dedicated media provider rather than
    relying on temporary local filesystem storage.
-   [ ] Prefer archive/soft-delete where historical orders refer to a
    product.

## Step 6.3 --- Inventory administration

Suggested endpoints:

  ---------------------------------------------------------------------------------------
  Method                  Endpoint                                Purpose
  ----------------------- --------------------------------------- -----------------------
  GET                     `/api/v1/admin/inventory`               List inventory

  GET                     `/api/v1/admin/inventory/low-stock`     List low-stock items

  POST                    `/api/v1/admin/inventory/adjustments`   Record stock adjustment

  GET                     `/api/v1/admin/inventory/movements`     View stock movement
                                                                  history
  ---------------------------------------------------------------------------------------

-   [ ] Record who made each adjustment and why.
-   [ ] Do not let dashboard code directly edit stock fields without
    recording a movement.
-   [ ] Support low-stock thresholds.
-   [ ] Keep stock reservation, sale deduction and return/restock logic
    consistent.

## Step 6.4 --- Order administration and fulfilment

Suggested endpoints:

  ------------------------------------------------------------------------------------
  Method                  Endpoint                             Purpose
  ----------------------- ------------------------------------ -----------------------
  GET                     `/api/v1/admin/orders`               List/search/filter all
                                                               orders

  GET                     `/api/v1/admin/orders/{id}`          View order

  PATCH                   `/api/v1/admin/orders/{id}/status`   Change allowed order
                                                               status

  POST                    `/api/v1/admin/orders/{id}/cancel`   Admin cancellation

  POST                    `/api/v1/admin/orders/{id}/refund`   Initiate/approve refund
                                                               under policy
  ------------------------------------------------------------------------------------

-   [ ] Add filtering by status, date, payment state and customer.
-   [ ] Define valid status transitions centrally in the order service.
-   [ ] Record the staff member and reason for each manual change.
-   [ ] Prevent staff from marking an unpaid order as paid manually
    without an audited reconciliation process.
-   [ ] Notify customers when customer-visible order statuses change.

## Step 6.5 --- Customer administration

Suggested endpoints:

  ---------------------------------------------------------------------------------------
  Method                  Endpoint                                Purpose
  ----------------------- --------------------------------------- -----------------------
  GET                     `/api/v1/admin/customers`               List/search customers

  GET                     `/api/v1/admin/customers/{id}`          View customer details

  GET                     `/api/v1/admin/customers/{id}/orders`   View customer order
                                                                  history
  ---------------------------------------------------------------------------------------

-   [ ] Limit access to personal information by staff role.
-   [ ] Avoid exposing passwords, tokens or payment credentials.
-   [ ] Log sensitive customer-account actions.

## Step 6.6 --- Promotions and banner administration

Suggested endpoints:

  Method   Endpoint                       Purpose
  -------- ------------------------------ ------------------------
  POST     `/api/v1/admin/coupons`        Create coupon
  PATCH    `/api/v1/admin/coupons/{id}`   Update coupon
  DELETE   `/api/v1/admin/coupons/{id}`   Disable/archive coupon
  POST     `/api/v1/admin/banners`        Create banner
  PATCH    `/api/v1/admin/banners/{id}`   Update banner
  DELETE   `/api/v1/admin/banners/{id}`   Disable/archive banner

## Step 6.7 --- Reports and analytics

Suggested endpoints:

  Method   Endpoint                              Purpose
  -------- ------------------------------------- ---------------------
  GET      `/api/v1/admin/analytics/overview`    Key store metrics
  GET      `/api/v1/admin/analytics/sales`       Sales over time
  GET      `/api/v1/admin/analytics/products`    Product performance
  GET      `/api/v1/admin/analytics/orders`      Order statistics
  GET      `/api/v1/admin/analytics/inventory`   Inventory summary

-   [ ] Define revenue carefully (for example, exclude failed, cancelled
    and refunded transactions as appropriate).
-   [ ] Use consistent date/time zones.
-   [ ] Add date-range filters.
-   [ ] Avoid calculating analytics from unverified payment states.
-   [ ] Consider database indexes or pre-aggregated reporting if data
    volume grows.

------------------------------------------------------------------------

# PHASE 7 --- API quality and maintainability

## Step 7.1 --- Consistent API contracts

-   [ ] Use a consistent success response structure.
-   [ ] Use a consistent error response structure.
-   [ ] Use correct HTTP status codes.
-   [ ] Validate request bodies and query parameters with schemas.
-   [ ] Keep database models separate from API response serialization.
-   [ ] Use pagination consistently.
-   [ ] Version routes under `/api/v1`.
-   [ ] Avoid returning internal stack traces to clients.

Example success response:

``` json
{
  "success": true,
  "message": "Request completed",
  "data": {}
}
```

Example error response:

``` json
{
  "success": false,
  "message": "The requested quantity is unavailable",
  "errors": {
    "quantity": ["Insufficient stock"]
  }
}
```

## Step 7.2 --- Background jobs

Use a background worker/scheduler when tasks should not depend on a
customer keeping the app open.

Potential jobs:

-   Expire unpaid orders.
-   Release expired stock reservations.
-   Send transactional email/push notifications.
-   Retry transient notification failures.
-   Process scheduled promotions.
-   Reconcile payment states where needed.

Choose a queue/scheduler appropriate to the deployment environment. Do
not rely on an in-process timer in a multi-worker production web server
for critical jobs.

## Step 7.3 --- Logging and monitoring

-   [ ] Add structured application logs.
-   [ ] Log order/payment state changes with correlation IDs.
-   [ ] Never log passwords, access tokens, secret keys or full payment
    credentials.
-   [ ] Monitor 5xx errors and slow endpoints.
-   [ ] Monitor payment webhook failures.
-   [ ] Monitor background job failures.
-   [ ] Add database backup and restore procedures.
-   [ ] Test a restore, not just backup creation.

## Step 7.4 --- API documentation

-   [ ] Maintain OpenAPI/Swagger documentation.
-   [ ] Document authentication requirements.
-   [ ] Document request and response schemas.
-   [ ] Document error codes.
-   [ ] Document webhook verification and event handling.
-   [ ] Keep documentation updated when routes change.

------------------------------------------------------------------------

# PHASE 8 --- End-to-end testing

Test real business journeys, not only individual endpoints.

## Customer journey tests

-   [ ] Register, verify and log in.
-   [ ] Browse categories and products.
-   [ ] Search, filter and paginate products.
-   [ ] View product variations.
-   [ ] Add, update and remove cart items.
-   [ ] Save and select a delivery address.
-   [ ] Apply a valid and invalid coupon.
-   [ ] Calculate checkout total.
-   [ ] Place an order.
-   [ ] Complete an online payment.
-   [ ] Receive payment confirmation.
-   [ ] View order history and order details.
-   [ ] Receive order status updates.
-   [ ] Cancel an eligible order.
-   [ ] Request a return if supported.
-   [ ] Submit a review if eligible.

## Critical failure and security tests

-   [ ] Payment fails and the order remains unpaid.
-   [ ] Customer closes the app after payment initialization.
-   [ ] Provider webhook arrives more than once.
-   [ ] Payment succeeds after a retry or delayed response.
-   [ ] Two customers attempt to buy the final unit simultaneously.
-   [ ] An unpaid order expires and stock is released.
-   [ ] A cancelled order does not release stock twice.
-   [ ] A customer attempts to access another customer's order.
-   [ ] A customer attempts to call an admin endpoint.
-   [ ] Invalid IDs and malformed request bodies return 4xx responses.
-   [ ] Rate limits apply to sensitive authentication routes.

## Staging acceptance

-   [ ] Run migrations on staging.
-   [ ] Run automated tests.
-   [ ] Test payment provider sandbox flows.
-   [ ] Test webhook delivery and signature validation.
-   [ ] Test the mobile app against staging.
-   [ ] Verify logs and error monitoring.
-   [ ] Confirm backup and restore procedure.

------------------------------------------------------------------------

# PHASE 9 --- Production readiness

-   [ ] Use production database and secure connection settings.
-   [ ] Configure all production secrets outside source control.
-   [ ] Disable debug mode.
-   [ ] Configure HTTPS.
-   [ ] Configure trusted CORS origins.
-   [ ] Configure production logging and monitoring.
-   [ ] Configure persistent media storage.
-   [ ] Configure background workers/schedulers.
-   [ ] Configure database backups.
-   [ ] Confirm payment live keys and webhook URLs.
-   [ ] Confirm production seed scripts are not executed.
-   [ ] Run migrations as a controlled deployment step.
-   [ ] Perform a final customer purchase and fulfilment test.
-   [ ] Prepare a rollback plan.

------------------------------------------------------------------------

# 10. Suggested Flask project organisation

Keep the existing project structure if it is already maintainable. If it
becomes difficult to manage, a modular structure could look like:

``` text
backend/
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── extensions.py
│   ├── models/
│   ├── modules/
│   │   ├── auth/
│   │   ├── users/
│   │   ├── addresses/
│   │   ├── catalog/
│   │   ├── cart/
│   │   ├── wishlist/
│   │   ├── checkout/
│   │   ├── inventory/
│   │   ├── orders/
│   │   ├── payments/
│   │   ├── shipping/
│   │   ├── promotions/
│   │   ├── reviews/
│   │   ├── notifications/
│   │   ├── support/
│   │   └── admin/
│   ├── services/
│   ├── schemas/
│   └── utils/
├── migrations/
├── tests/
├── requirements.txt
└── run.py
```

A module may contain `routes.py`, `services.py` and `schemas.py`. Keep
business rules in services rather than placing all logic inside route
handlers.

------------------------------------------------------------------------

# 11. Recommended priority order

Use this order to avoid building advanced features on top of unreliable
core operations.

  ----------------------------------------------------------------------------
                         Order Work item                 Priority
  ---------------------------- ------------------------- ---------------------
                             1 Baseline endpoint and app Critical
                               integration audit         

                             2 Database driver and       Critical
                               production configuration  

                             3 Secret management and     Critical
                               authentication hardening  

                             4 Database migrations       Critical

                             5 Input validation and      High
                               consistent errors         

                             6 Cart update/remove        High
                               operations                

                             7 Variation and stock       Critical
                               validation                

                             8 Concurrency-safe stock    Critical
                               reservation               

                             9 Payment retry/idempotency Critical
                               and webhook handling      

                            10 Unpaid-order expiry and   Critical
                               stock release             

                            11 Order lifecycle and       High
                               cancellation rules        

                            12 Checkout summary and      High
                               server-side totals        

                            13 Shipping/delivery rules   High

                            14 Payment history and       High
                               refund workflow           

                            15 Notifications and device  Medium
                               registration              

                            16 Promotions and coupon     Medium
                               management                

                            17 Admin authentication and  Critical before admin
                               permissions               dashboard

                            18 Admin                     High before admin
                               product/inventory/order   dashboard
                               APIs                      

                            19 Analytics and reporting   Medium

                            20 End-to-end staging and    Critical
                               production checks         
  ----------------------------------------------------------------------------

------------------------------------------------------------------------

# 12. Definition of done before starting the React admin dashboard

The backend is ready for admin-dashboard development when:

-   [ ] Existing customer app flows work against the current API.
-   [ ] The API has documented endpoints and consistent response
    formats.
-   [ ] Production configuration and authentication are secure.
-   [ ] Database migrations are version-controlled.
-   [ ] Cart and checkout totals are calculated on the backend.
-   [ ] Product variations and stock are validated correctly.
-   [ ] Concurrent orders cannot oversell stock.
-   [ ] Payment retries and duplicate webhooks are handled safely.
-   [ ] Failed, expired and cancelled orders follow defined stock rules.
-   [ ] Order and payment states are consistent and auditable.
-   [ ] Shipping rules are represented in the backend.
-   [ ] Admin/staff roles and server-side permissions are designed.
-   [ ] Admin APIs for products, inventory and orders are available or
    clearly specified.
-   [ ] Critical customer and payment journeys pass staging tests.

**Important:** Not every optional feature must be built before the admin
dashboard. Prioritise correctness of products, inventory, orders,
payments and permissions. Features such as reviews, support tickets and
advanced analytics can be scheduled according to the business
requirements.

------------------------------------------------------------------------

## Working rule for this roadmap

For every task:

1.  Inspect the existing implementation.
2.  Confirm whether it is missing, partial or complete.
3.  Write down the expected behaviour and API contract.
4.  Implement the smallest necessary change.
5.  Add or update automated tests.
6.  Test the affected mobile-app flow.
7.  Update API documentation.
8.  Mark the task complete only after the test passes.

This roadmap is a planning document. The supplied code review contains
static code observations; it does not establish that the deployed API
has passed live testing. Re-verify findings against the current branch
and staging environment before changing production.
