# AgriSmart Backend API & MySQL Database Integration (Python FastAPI)

High-performance, production-ready REST API backend for the **AgriSmart** Flutter mobile application, built with **Python 3**, **FastAPI**, **SQLAlchemy ORM**, **PyMySQL**, **Alembic**, and **MySQL 8.0**.

---

## 🛠 Technology Stack

- **Framework:** Python 3 + FastAPI
- **ASGI Server:** Uvicorn
- **Database:** MySQL 8.0+ / MySQL Workbench
- **ORM:** SQLAlchemy 2.0+ & PyMySQL
- **Data Validation & Serialization:** Pydantic v2
- **Authentication:** JWT (`pyjwt`), OAuth2 Password Bearer, and `bcrypt` password hashing
- **API Documentation:** Interactive Swagger UI (`/docs`) & ReDoc (`/redoc`)
- **CORS:** Pre-configured for Flutter Desktop/Web, Android Emulator (`10.0.2.2`), and Physical USB Debugging (`127.0.0.1` via ADB reverse)

---

## 🚀 Local Development Quick Start

### 1. Database Configuration (Local Development Example)
Ensure your local MySQL service is running on port `3306`. Below is a **local development `.env` example only** (do **not** use sample credentials, `root`, or placeholder secrets in production; configure TLS/SSL via `DATABASE_URL` / `DB_SSL_CA`, generate a strong cryptographic `JWT_SECRET`, and provision a real `PAYMENT_GATEWAY_WEBHOOK_SECRET`):

```env
# Local development example only — NOT recommended for production
PORT=8000
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=<YOUR_LOCAL_MYSQL_PASSWORD>
DB_NAME=<YOUR_LOCAL_DB_NAME>
JWT_SECRET=<GENERATE_64_CHAR_HEX_SECRET>
PAYMENT_GATEWAY_WEBHOOK_SECRET=
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=43200
```

### 2. Install Python Dependencies
```bash
python -m pip install -r requirements.txt
```

### 3. Start the FastAPI Server
```bash
# From d:\agre_smart_fast\backend:
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
Once started, the backend will be available at:
- **API Base:** `http://127.0.0.1:8000/api`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **Health Check:** `http://127.0.0.1:8000/api/health`

### 4. Run Automated Test Suite
```bash
python test_api.py
```

---

## 📱 Local Development Seed Accounts (Test/Demo Fixtures Only)

These accounts are populated on an empty local or isolated `agrismart_test` database by `seed_database_if_empty()` for local development and automated tests — **change or disable all default seed credentials before any production deployment**:

| Role | Name | Email | Password |
|---|---|---|---|
| **Farmer** | Rajesh Kumar | `rajesh.farmer@agrismart.com` | `Farmer@123` |
| **Customer** | Priya Sharma | `priya.customer@agrismart.com` | `Customer@123` |
| **Admin** | System Administrator | `admin@agrismart.com` | `Admin@123` |

---

## 📡 API Endpoints Overview

### Health & Docs
- `GET /api/health` - Server and MySQL database health check
- `GET /docs` - Swagger UI interactive documentation & tester
- `GET /redoc` - ReDoc API reference
- `GET /openapi.json` - OpenAPI 3.0 specification

### Authentication (`/api/auth`)
- `POST /api/auth/register` - Create new farmer or customer account (bcrypt hashed)
- `POST /api/auth/login` - Authenticate with email/mobile and return JWT token
- `POST /api/auth/token` - OAuth2 password bearer token endpoint for Swagger UI "Authorize" button
- `POST /api/auth/logout` - Invalidate user session
- `GET /api/auth/me` - Authenticated user profile

### Farmer Operations (`/api/farmer`)
- `GET /api/farmer/dashboard` - Stats (revenue, active listings, pending orders, demand)
- `GET /api/farmer/sales-history` - Weekly performance (Mon-Sun)
- `GET /api/farmer/products` - Farmer's listed crops
- `POST /api/farmer/products` - Add new product listing to marketplace
- `PUT /api/farmer/products/{id}` - Update product details
- `DELETE /api/farmer/products/{id}` - Remove listing
- `GET /api/farmer/orders` - Orders awaiting farmer action
- `PUT /api/farmer/orders/{id}/status` - Farmer-only order status updates (`pending -> confirmed -> processing -> shipped -> delivered`, or `rejected`/`cancelled` on `pending`)

### Customer Marketplace & Cart (`/api/customer`)
- `GET /api/customer/categories` - Produce categories (Vegetables, Fruits, Grains, Spices)
- `GET /api/customer/products` - Search and category filtering
- `GET /api/customer/products/{id}` - Specific product details
- `GET /api/customer/farmers` - Nearby verified organic farmers
- `GET /api/customer/cart` - User's active cart items
- `POST /api/customer/cart` - Add item to cart
- `PUT /api/customer/cart/{id}` - Adjust quantity (+/-)
- `DELETE /api/customer/cart/{id}` - Remove item
- `POST /api/customer/checkout` - Create order using server-side product pricing & stock checks and clear cart
- `GET /api/customer/orders` - Customer's past and active orders (optional `?status=all|active|delivered|cancelled_rejected`)
- `GET /api/customer/orders/{id}` - Customer's single order detail and chronological timeline
- `POST /api/customer/orders/{id}/cancel` - Customer-role-only cancellation of owned `pending` orders

### Payments (`/api/payments`)
- `POST /api/payments/record` - Record `'pending'` payment intent only (never marks `'paid'`)
- `POST /api/payments/webhook/capture` - HMAC-SHA256 verified capture webhook (`paymentStatus -> paid`, idempotent `200` duplicate ACK)
- `POST /api/payments/refund/confirm` - Admin audit reference logging (`501` while awaiting verified refund webhook)
- `POST /api/payments/webhook/refund` - HMAC-SHA256 verified refund webhook (`refund_pending -> refunded`, idempotent `200` duplicate ACK)

### AI Advisory & Insights (`/api/insights`)
- `GET /api/insights/predictions?window=7+Days` - Demand predictions by forecast window (7/30/90 days)
- `GET /api/insights/recommendations` - Smart AI selling recommendations
- `POST /api/insights/apply-strategy/{id}` - Apply recommendation strategy to logistics

### Admin Control Center (`/api/admin`)
- `GET /api/admin/dashboard` - KPI metrics (GMV, active users, disputes, uptime)
- `GET /api/admin/moderation` - Moderation queue reports
- `PUT /api/admin/moderation/{id}` - Resolve moderation dispute
- `GET /api/admin/compliance` - Supplier certification tracking
- `PUT /api/admin/compliance/{id}/renew` - Renew supplier compliance
- `GET /api/admin/orders` - Platform logistics orders
- `POST /api/admin/orders/{id}/cancel` - Admin cancellation for `pending`/`confirmed`/`processing` orders with mandatory reason
- `POST /api/admin/broadcast` - Broadcast weather/system alert to all users

### Notifications (`/api/notifications`)
- `GET /api/notifications` - Notifications list
- `PUT /api/notifications/{id}/read` - Mark notification as read

---

## 🔌 Connecting Android Mobile Device (e.g., OnePlus Nord CE4)

When debugging on a physical Android device over USB:
```bash
adb reverse tcp:8000 tcp:8000
```
This maps `http://127.0.0.1:8000` on your phone directly to the FastAPI server running on your PC.

For the Android emulator, `http://10.0.2.2:8000/api` is automatically used by `ApiEndpoints`.


## Customer Order Tracking, Cancellation & Refund APIs

- **Customer Order History & Live Timeline**:
  - `GET /api/customer/orders` (optional `?status=all|active|delivered|cancelled_rejected`): Returns enriched customer orders with item breakdown, payment/refund status, and fulfillment timeline.
  - `GET /api/customer/orders/{id}`: Returns full order detail (`CustomerOrder`) and audit-backed timeline (`order_status_events` with legacy timestamp fallback), enforcing customer ownership (`403`).
- **Checkout Pricing, Stock & Mixed-Farmer Isolation**:
  - `POST /api/customer/checkout` and `POST /api/orders`: Derive `unitPrice`, `subtotal`, and `totalAmount` strictly from DB `Product.pricePerKg` (ignoring client-submitted prices), validate product existence, `isAvailable`, `quantity > 0`, and `availableQuantity`, reject missing/deleted cart products cleanly (`400`) without fake farmer IDs, and reject mixed-farmer carts (`400`).
  - `GET /api/farmer/orders`: Filters items strictly to products owned by the authenticated farmer so legacy mixed-farmer rows never expose another farmer's items.
- **Role-Scoped Fulfillment & Cancellations**:
  - All `/api/farmer/*` routes (`/dashboard`, `/sales-history`, `/products*`, `/orders`, `/orders/{id}/status`) strictly require `role == 'farmer'` (`admin` and `customer` denied with `403`).
  - 5-stage sequential fulfillment: `pending -> confirmed -> processing -> shipped -> delivered` (`PUT /api/farmer/orders/{id}/status`, restricted to the explicitly assigned farmer with non-null `farmerId`).
  - `pending -> rejected` for farmer rejection (excluded alongside `cancelled` from both farmer revenue metrics and Admin GMV in `GET /api/admin/dashboard`, which returns `'₹0'` / `0.0` when empty).
  - `POST /api/customer/orders/{id}/cancel`: Strictly requires `role == 'customer'` and `order.customerId == current_user.id` for `pending` orders only (request body optional); denied (`403`) for farmers/admins/non-owners and blocked once `confirmed` or later (`400`).
  - `POST /api/admin/orders/{id}/cancel`: Admin cancellation (`require_admin`) for `pending`, `confirmed`, or `processing` orders requiring a non-whitespace `reason` (`>= 3` chars). Admins cannot advance/reject orders or cancel through `/api/farmer/orders/{id}/status` or `/api/orders/{id}/status` (`403`).
- **UPI Payment Capture & Refund Settlement Safety**:
  - Both `COD` and `UPI` orders start with `paymentStatus='pending'` at checkout. Client endpoints (`POST /api/payments/record`) log only `'pending'` payment intents and **cannot** mark an order `'paid'`.
  - `POST /api/payments/webhook/capture`: Transitions `Order.paymentStatus` to `'paid'` ONLY when `PAYMENT_GATEWAY_WEBHOOK_SECRET` is configured, `X-Provider-Signature` HMAC-SHA256 matches, amount (`INR`) matches `Order.totalAmount`, uncaptured order is non-terminal, and `providerPaymentId` is valid. Exact duplicate retries (same `orderId` + same `providerPaymentId`) safely return **`200 OK` (`duplicate: true`)** with zero duplicate records/notifications; conflicting IDs or cross-order reuse return **`409`**.
  - Cancelling or rejecting a **captured (`paid`)** order moves `paymentStatus` to `'refund_pending'`; cancelling an uncaptured `UPI` (`pending`) or `COD` order keeps `'pending'` (no refund required).
  - `POST /api/payments/refund/confirm`: Admin-only route enforcing `refundId` uniqueness (`409` on reuse) and audit fields (`refundActorUserId`, `refundNote`), returning `501` while keeping `paymentStatus='refund_pending'` until gateway/webhook confirmation.
  - `POST /api/payments/webhook/refund`: Verifies `X-Provider-Signature` HMAC-SHA256 against `PAYMENT_GATEWAY_WEBHOOK_SECRET` before marking `refund_pending -> refunded` and preserving original capture `paymentId`; exact duplicate same-ID retries safely return **`200 OK` (`duplicate: true`)** with zero duplicate records/notifications (`409` on conflicting IDs).
- **Remaining Requirements for Live Production Payments**:
  1. Provision real payment-provider credentials (`PAYMENT_GATEWAY_WEBHOOK_SECRET`, Razorpay/UPI merchant keys) via environment secrets.
  2. Add server-side payment order/intent creation (`razorpayOrderId`) returning provider checkout options to Flutter.
  3. Integrate Flutter gateway SDK / UPI intent flow in `CustomerCartSheet` so customers complete gateway checkout before `/api/payments/webhook/capture` marks the order `'paid'`.
  4. Connect `/api/payments/refund/confirm` (or an async refund worker) to the live provider Refund API and keep webhook reconciliation enabled.
- **Schema, Migrations & Isolated Test Database**:
  - Startup migration helper `ensure_order_tracking_columns(engine)` safely inspects `information_schema.columns` and `information_schema.statistics` scoped to `DATABASE()` for `orders.cancellationReason`, `orders.itemsJson`, `ENUM` values (`processing`, `rejected`, `refund_pending`), `order_items` (`unitPrice`/`subtotal` backfilling legacy `price`/`total`), `payments` (`refundId`, `refundActorUserId`, `refundNote`, `refundConfirmedAt`), and unique indexes `uq_payments_paymentId` & `uq_payments_refundId` (aborting safely without modifying data if duplicate IDs exist).
  - `backend/test_api.py` enforces an isolated test database (`agrismart_test`) and refuses to run against `agrisokat` or remote/production databases.
