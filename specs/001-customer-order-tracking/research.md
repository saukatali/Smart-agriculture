# Research & Architecture Decisions: Customer Order History and Live Order Tracking

**Feature**: `001-customer-order-tracking` | **Date**: 2026-12-02

> **Historical Note**: Sections 1–5 below capture the original Phase-0 architectural decisions (dated `2026-12-02`) before security remediation and hardening. Where later remediation superseded an initial assumption (UPI initial pending status, farmer-only enforcement on `/api/farmer/*`, verified webhook settlement, idempotent duplicate ACKs, server-side checkout pricing, and legacy migration safety), see the **Superseded / Current Verified Behavior** callouts below and at the end of this document.

## 1. Live Order Tracking Update Mechanism

- **Decision**: Use lifecycle-aware `Timer.periodic(Duration(seconds: 15), ...)` HTTP polling on the active Customer Order Detail / Tracking view paired with `WidgetsBindingObserver` (`AppLifecycleState.resumed` vs `paused`/`inactive`/`hidden`/`detached`), Flutter route/visibility awareness, and `RefreshIndicator` pull-to-refresh on both Order History and Order Tracking screens. Stop the timer automatically when the order reaches a terminal status (`delivered`, `cancelled`, `rejected`).
- **Rationale**: The existing client uses `Dio` (`dio: ^5.7.0`) and FastAPI REST endpoints with zero WebSocket/SSE/push dependencies (`pubspec.yaml`, `backend/requirements.txt`). Polling every 15 seconds strictly while an active order's tracking screen is visible and foregrounded requires zero extra packages or server connection state, complies with Render free-tier stateless web processes, and pauses cleanly when backgrounded or navigated away.
- **Alternatives Considered**:
  - *WebSockets / SSE*: Rejected because it adds persistent connection management, auth handshake complexity, and new client/server dependencies outside the current REST architecture.
  - *Manual refresh only*: Rejected per Q1 decision requiring automatic 15-second live updates while viewing active orders.

## 2. Order Status Workflow & Transition Enforcement

- **Decision**: Centralize an explicit role-scoped state-transition validator in `OrderService` (`backend/app/services/order_service.py`) governing all transitions across `pending`, `confirmed`, `processing`, `shipped`, `delivered`, `cancelled`, and `rejected`.
  - *(Superseded Phase-0 assumption regarding `admin` role on sequential fulfillment — see Current Behavior below.)* Original draft: Sequential fulfillment listed `farmer` / `admin`; Farmer rejection `pending -> rejected`; Customer cancellation `pending -> cancelled`; Admin cancellation `pending | confirmed | processing -> cancelled` with non-empty reason; Shipped/terminal cutoff.
- **Current Verified Implementation (Supersedes Phase-0 `admin` fulfillment assumption)**:
  - **Sequential Fulfillment (`farmer` owner ONLY)**: `pending -> confirmed -> processing -> shipped -> delivered`. Only the assigned `farmer` (`order.farmerId == actor.id`, non-null) may advance or reject orders; `admin` and `customer` accounts receive `HTTP 403` on `/api/farmer/*` (strictly gated via `require_role(["farmer"])` with no admin bypass) and `/api/orders/{id}/status`.
  - **Customer Cancellation (`customer` role + owner ONLY)**: `POST /api/customer/orders/{id}/cancel` strictly enforces `role == 'customer'` and `order.customerId == actor.id` on `pending` orders (`HTTP 403` for assigned farmers/admins/non-owners; `HTTP 400` once `confirmed` or beyond).
  - **Admin Cancellation**: Dedicated `POST /api/admin/orders/{id}/cancel` (`require_admin`) handles `pending | confirmed | processing -> cancelled` with a trimmed reason (`>= 3` chars).
  - **Checkout & Legacy Farmer Item Isolation**: Checkout derives `unitPrice`, `subtotal`, and `totalAmount` strictly from DB `Product.pricePerKg`, validates `isAvailable` and `availableQuantity` (`quantity > 0`), rejects deleted cart products (`HTTP 400`) without fake `farmerId=1`, and filters `GET /api/farmer/orders` items per DB `Product.farmerId` so legacy mixed-farmer rows never expose foreign items. Admin GMV (`get_admin_metrics`) excludes `'cancelled'` and `'rejected'` orders (returning `0.0` / `'₹0'` when empty).
- **Rationale**: Currently `OrderService.update_order_status` assigns `order.status = new_status.lower()` without checking prior status, actor role, farmer ownership, or cancellation reason, and `FarmerOrdersSheet` sends `'cancelled'` on `Reject` and skips `'processing'`. Centralizing validation in `OrderService` ensures UI buttons and direct API calls obey identical rules.
- **Alternatives Considered**:
  - *UI-only button hiding*: Rejected because direct API calls could bypass state cutoffs or allow unauthorized cross-user cancellations.
  - *Merging `cancelled` and `rejected`*: Rejected because business rules require distinct terminal outcomes in the customer timeline and separate farmer rejection vs. customer cancellation semantics.

## 3. Chronological Timeline & Legacy Order Compatibility

- **Decision**: Add an `OrderStatusEvent` (`order_status_events` table) linked via foreign key to `orders.id` (recording `status`, `actorRole`, `actorUserId`, `note`, and `createdAt`), plus nullable `cancellationReason` on `orders` (via an idempotent `information_schema` `ALTER TABLE` startup check alongside `Base.metadata.create_all` and `backend/sql/schema.sql`). For legacy orders created before `order_status_events` existed, synthesize completed/current/upcoming steps in `OrderService` from `Order.status`, `Order.createdAt`, and `Order.updatedAt` without fabricating intermediate stage timestamps (`timestamp: null` for unrecorded intermediate steps).
- **Rationale**: Storing discrete event rows preserves every stage timestamp (`Pending`, `Confirmed`, `Processing`, `Shipped`, `Delivered`, `Cancelled`, `Rejected`) without bloating `orders` with seven nullable timestamp columns, while `create_all` creates the new table automatically on both local MySQL and TiDB Cloud. Checking `information_schema.columns` ensures existing MySQL/TiDB databases gain `cancellationReason` safely without dropping data.
- **Alternatives Considered**:
  - *7 separate `*At` columns on `orders`*: Rejected as rigid and redundant with `OrderStatusEvent` audit notes/actor metadata.
  - *Backfilling fake intermediate timestamps on legacy orders*: Rejected because fabricated times mislead customers.

- **Current Verified Legacy Upgrade Behavior**: Startup helper `ensure_order_tracking_columns(engine)` inspects both `information_schema.columns` and `information_schema.statistics` scoped to `DATABASE()`, adds `orders.cancellationReason`, `orders.itemsJson`, `order_items.unitPrice`/`subtotal` (backfilling legacy `price`/`total`), `payments.refundId` & refund audit columns, extends ENUMs, and adds unique indexes `uq_payments_paymentId` & `uq_payments_refundId`—inspecting existing non-`NULL` duplicates beforehand and aborting safely without altering or deleting records if conflicts exist.

## 4. Independent Payment Status & Refund Confirmation Flow

- **Decision (Historical Phase-0 Draft — Superseded on UPI Checkout & Direct Admin Refund Transition)**: Keep `Order.status` and `Order.paymentStatus` decoupled (`pending`, `paid`, `refund_pending`, `refunded`, `failed`). When an order with `paymentStatus == "paid"` transitions to `cancelled` or `rejected`, set `Order.paymentStatus = "refund_pending"`. *(Outdated Phase-0 Rationale Note)* Originally drafted to preserve pre-existing `OrderService.create_order` (`COD -> pending`, non-`COD -> paid`) and allow `POST /api/payments/refund/confirm` with admin auth or webhook to transition `refund_pending -> refunded`.
- **Current Verified Payment & Webhook Behavior (Supersedes Phase-0 Draft)**:
  - **Both `COD` and `UPI` orders start in `paymentStatus = 'pending'` at checkout** (`OrderService.create_order`); client `POST /api/payments/record` records only `'pending'` intent and **never** sets `'paid'`.
  - **Verified Capture Webhook Only**: Only `POST /api/payments/webhook/capture` with `PAYMENT_GATEWAY_WEBHOOK_SECRET` + matching HMAC-SHA256 `X-Provider-Signature`, `'INR'` currency, exact amount match, and non-terminal order state transitions `paymentStatus` to `'paid'`. Cancelling an uncaptured `UPI` (`pending`) or `COD` order leaves `'pending'` (no refund needed).
  - **Verified Refund Settlement Only**: Manual admin `POST /api/payments/refund/confirm` logs `refundId`, `refundActorUserId`, and `refundNote` (`409` on duplicate ID) and returns **`HTTP 501`** leaving `'refund_pending'`. Only HMAC-SHA256 verified `POST /api/payments/webhook/refund` transitions `'refund_pending' -> 'refunded'` (preserving capture `paymentId`).
  - **Idempotent Duplicate Webhooks**: Exact same-order + same-reference capture or refund webhook retries return **`HTTP 200` (`duplicate: true`)** with zero duplicate `Payment` or `Notification` rows, guarded by `with_for_update()` row locks and `IntegrityError` -> `409` conflict handling.
- **Alternatives Considered**:
  - *Marking UPI orders `refunded` immediately on cancel*: Rejected explicitly by business rules because provider settlement is asynchronous.

## 5. Flutter Navigation & Existing Architecture Reuse

- **Decision**: Activate `MainShellScreen` bottom navigation index `2` (`Orders`) for `AppRole.customer` to render a new `CustomerOrdersScreen`, add a `"Track Order"` / `"View My Orders"` action in `CustomerCartSheet`'s post-checkout confirmation dialog (invoking a callback to open the new order's tracking view or the `Orders` tab), and add `CustomerOrderDetailScreen` + reusable `OrderTimelineWidget`. Extend `OrderService` (`lib/services/order_service.dart`), `AdminService` (`lib/services/admin_service.dart`), `ApiService` (`lib/services/api_service.dart`), and `ApiEndpoints` (`lib/core/network/api_endpoints.dart`), and update `FarmerOrdersSheet` to add `Start Processing` (`confirmed -> processing`) and send `'rejected'` on `Reject` (`pending -> rejected`) plus optional admin cancellation with mandatory reason dialog.
- **Rationale**: In `MainShellScreen` (`lib/screens/main_shell_screen.dart`), tab index `2` (`Orders`) currently falls back to `CustomerHomeScreen` for customers, and `CustomerService.getOrders()` / `OrderService.getCustomerOrders()` already point to `/api/customer/orders`. Wiring the existing tab and extending `OrderService` keeps changes localized, respects `AppColors`/`AppTheme`, and keeps `FarmerDashboardScreen` and `AdminControlCenterScreen` working seamlessly. Also update `InsightService.get_farmer_dashboard` revenue calculation (`Order.status.notin_(["cancelled", "rejected"])`) so rejected orders are excluded alongside cancelled orders.
- **Alternatives Considered**:
  - *Opening order history inside a modal bottom sheet only*: Rejected because active 15-second live polling, status filters, and detailed item/timeline inspection fit a dedicated tab screen + detail push route much better while matching `AgriSmartBottomNav`.

