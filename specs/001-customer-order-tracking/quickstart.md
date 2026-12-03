# Quickstart Validation Guide: Customer Order History & Live Tracking

**Feature**: `001-customer-order-tracking` | **Plan**: [plan.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/plan.md)

## 1. Prerequisites

- Local MySQL 8.0+ running (app runtime configured in `backend/.env` with `DB_NAME=agrisokat`; automated backend tests force isolated `agrismart_test` and refuse to run against `agrisokat`) or TiDB Cloud Serverless `DATABASE_URL`.
- Python virtual environment at `backend\.venv` with dependencies from [requirements.txt](file:///d:/agre_smart_fast/backend/requirements.txt).
- Flutter SDK (`>=3.0.0 <4.0.0`) with dependencies installed via `flutter pub get`.
- For physical Android USB debugging: `adb reverse tcp:8000 tcp:8000`.

---

## 2. Backend Verification

1. **Start FastAPI backend**:
   ```powershell
   cd d:\agre_smart_fast\backend
   .\.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```
   Startup executes `ensure_order_tracking_columns` (`information_schema.columns` + `information_schema.statistics` checks scoped to `DATABASE()`), creating `order_status_events`, `orders.cancellationReason`, `payments.refundId`, and missing unique indexes (`uq_payments_paymentId`, `uq_payments_refundId`, aborting safely without modifying rows if conflicting duplicates exist). *(Do **not** run test resets against `agrisokat`.)*

2. **Run Automated API Integration Suite (`agrismart_test` only)**:
   ```powershell
   cd d:\agre_smart_fast
   backend\.venv\Scripts\python backend\test_api.py
   ```
   Optional safety-guard probe (must refuse execution with exit code `1`):
   ```powershell
   $env:TEST_DB_NAME='agrisokat'; backend\.venv\Scripts\python backend\test_api.py
   ```
   Expected coverage (detailed in [order-tracking-api.yaml](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/contracts/order-tracking-api.yaml)):
   - Both `COD` and `UPI` checkouts start with `paymentStatus='pending'`, and server-side product prices (`Product.pricePerKg`), stock (`availableQuantity`), availability, and positive quantities are enforced on both cart and direct-item checkouts (deleted cart items rejected cleanly with `400`, never falling back to a fake `farmerId=1`).
   - `GET /api/customer/orders` returns customer-only orders with `items`, `paymentStatus`, and `timeline` under `2.0s` (`SC-001`); `GET /api/farmer/orders` returns only items belonging to that farmer's products (blocking legacy mixed-farmer item exposure).
   - Strict role isolation: `/api/farmer/*` rejects `admin`/`customer` (`403`); `/api/customer/orders/{id}/cancel` requires `customer` role and `customerId` ownership (`403` for assigned farmer/admin/other customers); `/api/admin/*` requires `admin`, and Admin GMV excludes `cancelled` and `rejected` orders (returning `0` / `'₹0'` with no hardcoded fallback).
   - Farmer transitions `Pending -> Confirmed -> Processing -> Shipped -> Delivered` and `Pending -> Rejected` succeed sequentially and record `OrderStatusEvent` timestamps.
   - Customer cancellation succeeds on `Pending`, fails on `Confirmed+`; admin cancel works on `Pending`/`Confirmed`/`Processing` with trimmed non-empty reason and fails on `Shipped`/`Delivered`.
   - Only signed `POST /api/payments/webhook/capture` marks `'paid'`; cancelled/rejected paid `UPI` sets `paymentStatus=refund_pending`; manual `POST /api/payments/refund/confirm` logs audit reference returning `501` keeping `refund_pending`; only signed `POST /api/payments/webhook/refund` marks `'refunded'`; exact duplicate capture/refund webhook retries return `200` (`duplicate: true`) with zero duplicate `Payment`/`Notification` records (`409` on conflicting IDs).

---

## 3. Flutter Verification

1. **Run Static Analysis & Widget/Unit Tests**:
   ```powershell
   cd d:\agre_smart_fast
   flutter analyze --no-pub
   flutter test --no-pub
   ```
   Expected coverage:
   - Zero analyzer issues against [analysis_options.yaml](file:///d:/agre_smart_fast/analysis_options.yaml).
   - Unit tests for `OrderService` and `ApiEndpoints` new routes.
   - Widget tests for `CustomerOrdersScreen`, `CustomerOrderDetailScreen` / `OrderTimelineWidget` (5-stage timeline, `Cancelled`/`Rejected` terminal states, `Refund Pending` / `No Refund Needed (Unpaid)` vs `COD` display, 15s polling lifecycle pause/resume/stop, and responsive rendering across `320px`–`412px` widths), and `FarmerOrdersSheet` (`Start Processing`, `Reject`, admin `getAllOrders()`, and `501` refund pending behavior).

---

## 4. End-to-End Manual Walkthrough (Physical Device — `T044`)

1. Sign in as seeded Customer (`priya.customer@agrismart.com` / `Customer@123`).
2. Add produce to cart, checkout with `UPI`, and tap the post-checkout **Track Order** shortcut -> confirm the new order opens in `Pending` status with `UPI Pending` payment status (`paymentStatus='pending'`) and 15s live polling active.
3. Open **Orders** bottom-nav tab -> confirm newest-first list shows Order ID (`ORD-...`), date, items, quantity, prices, total, payment badge (`UPI Pending` or `Paid` after verified capture webhook), and `Pending` badge.
4. On another device/Swagger (`/docs`), sign in as Farmer (`rajesh.farmer@agrismart.com` / `Farmer@123`) and advance the order: `Confirm Order` -> `Start Processing` -> `Mark Shipped` -> `Mark Delivered`.
5. Keep Customer tracking view open and verify automatic refresh updates the timeline within 15s; background the app or switch tabs and confirm polling pauses until returning.
6. Place two more `Pending` orders (`UPI` and `COD`) and test customer cancellation -> uncaptured `UPI` shows `Cancelled` + `No Refund Needed (Unpaid)`, a webhook-captured `UPI` order shows `Cancelled` + `Refund Pending` (then `Refunded` only after verified `POST /api/payments/webhook/refund`; manual admin `/api/payments/refund/confirm` returns `501` keeping `Refund Pending`), and `COD` shows `Cancelled` + `No Refund Needed (COD)`.

