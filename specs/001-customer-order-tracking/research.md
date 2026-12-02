# Research & Architecture Decisions: Customer Order History and Live Order Tracking

**Feature**: `001-customer-order-tracking` | **Date**: 2026-12-02

## 1. Live Order Tracking Update Mechanism

- **Decision**: Use lifecycle-aware `Timer.periodic(Duration(seconds: 15), ...)` HTTP polling on the active Customer Order Detail / Tracking view paired with `WidgetsBindingObserver` (`AppLifecycleState.resumed` vs `paused`/`inactive`/`hidden`/`detached`), Flutter route/visibility awareness, and `RefreshIndicator` pull-to-refresh on both Order History and Order Tracking screens. Stop the timer automatically when the order reaches a terminal status (`delivered`, `cancelled`, `rejected`).
- **Rationale**: The existing client uses `Dio` (`dio: ^5.7.0`) and FastAPI REST endpoints with zero WebSocket/SSE/push dependencies (`pubspec.yaml`, `backend/requirements.txt`). Polling every 15 seconds strictly while an active order's tracking screen is visible and foregrounded requires zero extra packages or server connection state, complies with Render free-tier stateless web processes, and pauses cleanly when backgrounded or navigated away.
- **Alternatives Considered**:
  - *WebSockets / SSE*: Rejected because it adds persistent connection management, auth handshake complexity, and new client/server dependencies outside the current REST architecture.
  - *Manual refresh only*: Rejected per Q1 decision requiring automatic 15-second live updates while viewing active orders.

## 2. Order Status Workflow & Transition Enforcement

- **Decision**: Centralize an explicit role-scoped state-transition validator in `OrderService` (`backend/app/services/order_service.py`) governing all transitions across `pending`, `confirmed`, `processing`, `shipped`, `delivered`, `cancelled`, and `rejected`.
  - **Sequential Fulfillment (`farmer` / `admin`)**: `pending -> confirmed -> processing -> shipped -> delivered`.
  - **Farmer Rejection / Cancellation**: `pending -> rejected` (primary farmer `Reject` action) or `pending -> cancelled` — strictly limited to `pending` orders assigned to that farmer.
  - **Customer Cancellation**: `pending -> cancelled` — strictly limited to `pending` orders owned by that customer (`order.customerId == current_user.id`).
  - **Admin Cancellation**: `pending | confirmed | processing -> cancelled` — requires a non-empty `cancellationReason` (stripped length >= 3 characters or non-whitespace).
  - **Terminal & Cutoff Guard**: `delivered`, `cancelled`, and `rejected` permit zero further transitions; `shipped` cannot be cancelled by any role (`customer`, `farmer`, or `admin`).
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

## 4. Independent Payment Status & Refund Confirmation Flow

- **Decision**: Keep `Order.status` and `Order.paymentStatus` decoupled (`pending`, `paid`, `refund_pending`, `refunded`, `failed`). When an order with `paymentStatus == "paid"` (e.g., paid `UPI`) transitions to `cancelled` or `rejected`, set `Order.paymentStatus = "refund_pending"` (and sync matching `Payment.status = "refund_pending"` if a `Payment` row exists) — never `"refunded"`. Add a dedicated provider-confirmation service method and endpoint (`POST /api/payments/refund/confirm`) requiring admin authentication or configured webhook verification plus a non-empty provider refund reference (`providerRefundId`) to transition `refund_pending -> refunded`. Unpaid `COD` orders (`paymentStatus == "pending"`) retain `paymentStatus = "pending"` and never enter `refund_pending`.
- **Rationale**: Preserves existing `PaymentService.record_payment` and `OrderService.create_order` behavior (`COD -> pending`, non-`COD -> paid`) while strictly guaranteeing refunds are never reported as completed without provider confirmation. Note: `backend/sql/schema.sql` ENUM for `orders.paymentStatus` will be updated to include `'refund_pending'`, whereas SQLAlchemy-created MySQL/TiDB tables already use `VARCHAR(50)`.
- **Alternatives Considered**:
  - *Marking UPI orders `refunded` immediately on cancel*: Rejected explicitly by business rules because provider settlement is asynchronous.

## 5. Flutter Navigation & Existing Architecture Reuse

- **Decision**: Activate `MainShellScreen` bottom navigation index `2` (`Orders`) for `AppRole.customer` to render a new `CustomerOrdersScreen`, add a `"Track Order"` / `"View My Orders"` action in `CustomerCartSheet`'s post-checkout confirmation dialog (invoking a callback to open the new order's tracking view or the `Orders` tab), and add `CustomerOrderDetailScreen` + reusable `OrderTimelineWidget`. Extend `OrderService` (`lib/services/order_service.dart`), `AdminService` (`lib/services/admin_service.dart`), `ApiService` (`lib/services/api_service.dart`), and `ApiEndpoints` (`lib/core/network/api_endpoints.dart`), and update `FarmerOrdersSheet` to add `Start Processing` (`confirmed -> processing`) and send `'rejected'` on `Reject` (`pending -> rejected`) plus optional admin cancellation with mandatory reason dialog.
- **Rationale**: In `MainShellScreen` (`lib/screens/main_shell_screen.dart`), tab index `2` (`Orders`) currently falls back to `CustomerHomeScreen` for customers, and `CustomerService.getOrders()` / `OrderService.getCustomerOrders()` already point to `/api/customer/orders`. Wiring the existing tab and extending `OrderService` keeps changes localized, respects `AppColors`/`AppTheme`, and keeps `FarmerDashboardScreen` and `AdminControlCenterScreen` working seamlessly. Also update `InsightService.get_farmer_dashboard` revenue calculation (`Order.status.notin_(["cancelled", "rejected"])`) so rejected orders are excluded alongside cancelled orders.
- **Alternatives Considered**:
  - *Opening order history inside a modal bottom sheet only*: Rejected because active 15-second live polling, status filters, and detailed item/timeline inspection fit a dedicated tab screen + detail push route much better while matching `AgriSmartBottomNav`.

