# Quickstart Validation Guide: Customer Order History & Live Tracking

**Feature**: `001-customer-order-tracking` | **Plan**: [plan.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/plan.md)

## 1. Prerequisites

- Local MySQL 8.0+ running (configured in `backend/.env` with `DB_NAME=agrisokat`) or TiDB Cloud Serverless `DATABASE_URL`.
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
   Verify startup creates `order_status_events` and ensures `orders.cancellationReason` exists without breaking existing rows.

2. **Run Automated API Integration Suite**:
   ```powershell
   cd d:\agre_smart_fast
   backend\.venv\Scripts\python backend\test_api.py
   ```
   Expected coverage (detailed in [order-tracking-api.yaml](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/contracts/order-tracking-api.yaml)):
   - `GET /api/customer/orders` returns customer-only orders with `items`, `paymentStatus`, and `timeline`.
   - `GET /api/customer/orders/{id}` returns full timeline and returns `403` for another customer's order.
   - Farmer transitions `Pending -> Confirmed -> Processing -> Shipped -> Delivered` succeed sequentially and record `OrderStatusEvent` timestamps.
   - Invalid transitions (e.g., `Pending -> Shipped`, transitions out of `Delivered`/`Cancelled`/`Rejected`, cross-farmer updates) fail with `400`/`403`.
   - Customer cancellation succeeds on `Pending`, fails on `Confirmed+`; farmer `Reject` sets `Rejected` on `Pending` only; admin cancel works on `Pending`/`Confirmed`/`Processing` with non-empty reason and fails after `Shipped`.
   - Cancelled/rejected paid `UPI` order sets `paymentStatus=refund_pending` (not `refunded`) until `POST /api/payments/refund/confirm` supplies a `providerRefundId`; unpaid `COD` order stays `paymentStatus=pending`.

---

## 3. Flutter Verification

1. **Run Static Analysis & Widget/Unit Tests**:
   ```powershell
   cd d:\agre_smart_fast
   flutter analyze
   flutter test
   ```
   Expected coverage:
   - Zero analyzer issues against [analysis_options.yaml](file:///d:/agre_smart_fast/analysis_options.yaml).
   - Unit tests for `OrderService` and `ApiEndpoints` new routes.
   - Widget tests for `CustomerOrdersScreen`, `CustomerOrderDetailScreen` / `OrderTimelineWidget` (5-stage timeline, `Cancelled`/`Rejected` terminal states, `Refund Pending` vs COD display, 15s polling lifecycle pause/resume/stop, and responsive rendering across `320px`–`412px` widths), and `FarmerOrdersSheet` (`Start Processing` + `Reject`).

---

## 4. End-to-End Manual Walkthrough

1. Sign in as seeded Customer (`priya.customer@agrismart.com` / `Customer@123`).
2. Add produce to cart, checkout with `UPI`, and tap the post-checkout **Track Order** shortcut -> confirm the new order opens in `Pending` status with 15s live polling active.
3. Open **Orders** bottom-nav tab -> confirm newest-first list shows Order ID (`ORD-...`), date, items, quantity, prices, total, payment status (`Paid`), and `Pending` badge.
4. On another device/Swagger (`/docs`), sign in as Farmer (`rajesh.farmer@agrismart.com` / `Farmer@123`) and advance the order: `Confirm Order` -> `Start Processing` -> `Mark Shipped` -> `Mark Delivered`.
5. Keep Customer tracking view open and verify automatic refresh updates the timeline within 15s; background the app or switch tabs and confirm polling pauses until returning.
6. Place two more `Pending` orders (`UPI` and `COD`) and test customer cancellation -> `UPI` shows `Cancelled` + `Refund Pending` (then `Refunded` only after `POST /api/payments/refund/confirm`), while `COD` shows `Cancelled` + no refund required.

