# Implementation Plan: Customer Order History and Live Order Tracking

**Branch**: `001-customer-order-tracking` | **Date**: 2026-12-02 | **Spec**: [spec.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/spec.md)

**Input**: Feature specification from `/specs/001-customer-order-tracking/spec.md`

## Summary

Extend AgriSmart's existing Flutter client and FastAPI/MySQL/TiDB backend to deliver Customer Order History and Live Order Tracking with minimal, backwards-compatible changes and **zero new dependencies**. Reuses existing `Order`, `OrderItem`, `Payment`, `Notification`, `OrderService`, `PaymentService`, `ApiClient`, `ApiEndpoints`, `MainShellScreen`, and `AppColors`/`AppTheme`, while adding:
1. Chronological milestone persistence (`order_status_events`), nullable `orders.cancellationReason`, ORM mapping fix for `orders.itemsJson`, `seeder.py` `order_items` seeding, and legacy-order timeline/item fallback.
2. Backend-enforced role/state-transition validation across all status-update routes (`Pending -> Confirmed -> Processing -> Shipped -> Delivered`, farmer `Reject -> rejected`, customer/farmer/admin cancellation rules with trimmed non-empty admin reasons, and independent `paid -> refund_pending -> refunded` payment/upsert handling).
3. Customer-only bottom-navigation `Orders` tab (`CustomerOrdersScreen`), post-checkout `"Track Order"` shortcut, detailed `CustomerOrderDetailScreen` with `OrderTimelineWidget` and 15-second lifecycle- and route-aware polling + pull-to-refresh, and `FarmerOrdersSheet` updates (`Start Processing`, `Reject -> rejected`, and `getAllOrders()` for admin mode).

## Technical Context

**Language/Version**: Dart (`>=3.0.0 <4.0.0`, Flutter Material 3) + Python 3 (FastAPI `>=0.115.0`)
**Primary Dependencies**:
- Mobile: `dio` (`^5.7.0`), `flutter_secure_storage` (`^9.2.4`), `shared_preferences` (`^2.3.2`), `cached_network_image` (`^3.4.1`), `cupertino_icons` (`^1.0.8`) — **zero new packages** (`dart:async` `Timer`, `WidgetsBindingObserver`, and `ModalRoute.secondaryAnimation` + explicit dialog pause/resume manage 15s polling lifecycle)
- Backend: `fastapi`, `uvicorn[standard]`, `sqlalchemy` (`>=2.0.0`), `pymysql`, `pydantic` (`>=2.8.0`), `pydantic-settings`, `pyjwt`, `bcrypt`, `certifi` — **zero new packages**
**Storage**: MySQL 8.0+ (local development) and TiDB Cloud Serverless (production TLS); extends existing `orders`, `order_items`, `payments`, and `notifications` tables with `order_status_events`, nullable `orders.cancellationReason`, and properly mapped `orders.itemsJson`
**Testing**: `backend/test_api.py` (FastAPI `TestClient`) + `flutter analyze` and `flutter test` (`test/api_client_test.dart`, `test/product_image_test.dart`, `test/widget_test.dart`, plus deterministic offline `test/order_tracking_test.dart`)
**Target Platform**: Android mobile client (`com.example.agrismart`, `maxWidth: 440` responsive shell) + Linux/Render web container backend
**Project Type**: Dual-stack Mobile (`lib/`, `android/`, `test/`) + REST API (`backend/`) monorepo
**Performance Goals**: Order history (`GET /api/customer/orders`) and detail (`GET /api/customer/orders/{id}`) endpoints respond under 200ms locally (<2s end-to-end SC-001); 15s polling fetches single-order detail by primary key
**Constraints**:
- Preserve existing `StatefulWidget` + `ChangeNotifier` (`AuthService`), `ApiClient`/`ApiEndpoints`, `AppColors`/`AppTheme`, and `routers -> schemas -> services -> models` structure without touching unrelated files (`lib/main.dart`, etc.)
- Keep order status and payment status separate; never mark `UPI` refunds `refunded` without verified provider confirmation (`refund_pending` intermediate state; upsert `Payment` if absent; no refund for unpaid `COD`)
- Maintain full backwards compatibility for existing `orders` rows lacking `OrderStatusEvent` or `OrderItem` rows (legacy `itemsJson` fallback)
- Pause 15s polling immediately when tracking screen is inactive, covered by a dialog/sub-route, or app is backgrounded; stop polling when terminal (`delivered`, `cancelled`, `rejected`)
**Scale/Scope**: Minimal incremental extension (no rebuilding/replacing existing workflows)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Gate Check (Pre-Design & Post-Design) | Status |
|---|---|---|
| **I. Modular Architecture & Stack Preservation** | Backend transition rules, ownership enforcement, timeline construction, and refund handling reside in `OrderService` and `PaymentService`, called by existing routers and validated by Pydantic v2 schemas. Flutter UI uses `OrderService`, `AdminService`, `ApiService`, `ApiClient`, and `ApiEndpoints` with `StatefulWidget` + `ChangeNotifier` — zero direct `Dio` calls or external state packages. | PASS |
| **II. API Design & Data Contract Integrity** | Routes stay under `/api/*`, keep existing response keys intact (`GET /api/customer/orders` returns `CustomerOrderSummary` with optional `timeline`; `GET /api/customer/orders/{id}` returns `CustomerOrderDetail` requiring `timeline`), and follow FastAPI `HTTPException` (`{"detail": ...}`) and `422`/`500` (`{"success": false, "message": ..., "detail": ...}`) error shapes (`ErrorEnvelope`). MySQL 8.0 / TiDB Cloud `utf8mb4` compatibility maintained across ORM, `seeder.py`, and `schema.sql`. | PASS |
| **III. Role-Based Security & Credential Hygiene (NON-NEGOTIABLE)** | Customer endpoints enforce `get_current_user` + `order.customerId == current_user.id`. Farmer updates enforce `order.farmerId == current_user.id` for `farmer` role. Admin cancel (across all status-update routes) requires admin privileges + trimmed non-empty reason; refund confirmation requires `require_admin` + non-whitespace `providerRefundId`. `Orders` tab stays behind `MainShellScreen` auth gate. Refunds never report `refunded` without provider confirmation. | PASS |
| **IV. End-to-End Verification & Testing Discipline** | `backend/test_api.py` extended for history items, tracking timeline, Farmer #1 vs Farmer #2 ownership (`403`), state transitions, role cancellation rules, `refund_pending -> refunded` (with and without pre-existing `Payment` row), COD no-refund, and `<2s` response-time check (`SC-001`). Flutter `flutter analyze` + `flutter test` extended with deterministic offline mocks for `OrderService`, UI timeline/states, immediate polling pause/resume/stop, `FarmerOrdersSheet` admin/farmer modes, and `320px`–`412px` widths. | PASS |
| **V. UI Consistency & Cloud/Local Simplicity** | Uses `AppColors`, `AppTheme.lightTheme`, `AgriSmartAppBar`, `AgriSmartBottomNav`, `CropVisualWidget`, and `ProductImageResolver` inside `maxWidth: 440`. Zero extra infra beyond existing REST polling. | PASS |
| **VI. Living Documentation & Contract Discoverability** | OpenAPI contract documented in [order-tracking-api.yaml](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/contracts/order-tracking-api.yaml); FastAPI route metadata, `backend/sql/schema.sql`, `backend/README.md`, and `README.md` updated in sync. | PASS |

*Post-Design Re-Check*: Zero violations; no Complexity Tracking exceptions needed.

## Database Migration & Backwards-Compatibility Strategy

1. **New Table (`order_status_events`)**:
   - Defined as SQLAlchemy model `OrderStatusEvent` (`backend/app/models/order.py`), exported in `backend/app/models/__init__.py`, and created automatically at app startup by `Base.metadata.create_all(bind=engine)` on both local MySQL and TiDB Cloud.
   - Matching `CREATE TABLE IF NOT EXISTS order_status_events ...` added to [schema.sql](file:///d:/agre_smart_fast/backend/sql/schema.sql).
2. **Existing `orders` Table Extensions (`cancellationReason` & `itemsJson` Fix)**:
   - Add nullable `cancellationReason = Column(Text, nullable=True)` and fix `itemsJson = Column(Text, nullable=True)` on `Order` (`backend/app/models/order.py`) and in [schema.sql](file:///d:/agre_smart_fast/backend/sql/schema.sql).
   - Add an idempotent startup schema-sync helper `ensure_order_tracking_columns(engine)` in [connection.py](file:///d:/agre_smart_fast/backend/app/database/connection.py) (invoked in [main.py](file:///d:/agre_smart_fast/backend/app/main.py) `lifespan` after `create_all`): queries `information_schema.columns` scoped to `table_schema = DATABASE()` for `orders.cancellationReason` (`TEXT NULL`) and `orders.itemsJson` (`LONGTEXT NULL`), executing `ALTER TABLE` only when absent—preventing `Unknown column` errors on pre-existing MySQL/TiDB databases without touching existing rows.
3. **`order_items` & `paymentStatus` Schema Alignment (`schema.sql` & `seeder.py`)**:
   - Align `backend/sql/schema.sql` `order_items` column names from `price`/`total` to `unitPrice`/`subtotal` (matching `OrderItem` ORM and live MySQL) and include `'refund_pending'` in `orders.paymentStatus` `ENUM` for fresh SQL runs (ORM-created tables already use `VARCHAR(50)`).
   - Update `backend/app/database/seeder.py` so fresh database seeding also populates `order_items` rows and initial `'pending'` `order_status_events` for seeded orders (`1..5`).
4. **Legacy Order Fallback**:
   - Pre-existing `orders` rows with zero `order_status_events` synthesize timeline milestones cleanly (`pending` uses `createdAt`; current active/terminal step uses `updatedAt`; intermediate unrecorded steps mark `"completed"` with `timestamp: null`).
   - Pre-existing/seeded `orders` rows with zero `order_items` rows fall back safely to parsing `Order.itemsJson` inside `OrderService._serialize_order_items`.
   - `OrderService.create_order` inserts an initial `"pending"` `OrderStatusEvent` row for every newly checked-out order.

## Exact Files Requiring Changes

### Backend (`backend/`)

| File | Planned Change |
|---|---|
| `backend/app/models/order.py` | Add `cancellationReason` (`Text`, nullable), fix `itemsJson = Column(Text, nullable=True)`, add `status_events` relationship on `Order`, and add `OrderStatusEvent` model |
| `backend/app/models/__init__.py` | Export `OrderStatusEvent` so `Base.metadata.create_all` registers it |
| `backend/app/database/seeder.py` | Seed matching `order_items` (`unitPrice`, `subtotal`) and initial `'pending'` `order_status_events` rows for seeded orders (`1..5`) |
| `backend/app/database/connection.py` | Add idempotent `ensure_order_tracking_columns(engine)` checking `information_schema.columns` (`table_schema = DATABASE()`) for `orders.cancellationReason` and `orders.itemsJson` |
| `backend/app/main.py` | Call `ensure_order_tracking_columns(engine)` in `lifespan` right after `Base.metadata.create_all` |
| `backend/app/schemas/order.py` | Add `OrderItemDetail`, `OrderTimelineStepResponse`, `OrderStatusEventResponse`, `CustomerCancelRequest`, `AdminCancelRequest`, `RefundConfirmRequest` with stripped non-whitespace `@field_validator`; extend `OrderStatusUpdate` with optional `reason` and `OrderResponse` with `paymentStatus`, `cancellationReason`, `timeline` |
| `backend/app/services/order_service.py` | Centralize transition matrix & role/ownership enforcement (`Pending->Confirmed->Processing->Shipped->Delivered`, farmer `Pending->Rejected|Cancelled`, customer `Pending->Cancelled`, admin `Pending|Confirmed|Processing->Cancelled` with trimmed mandatory reason enforced across all routes, blocked `Shipped`/`Delivered`/terminal); record `OrderStatusEvent`; enrich `get_customer_orders` (with `itemsJson` fallback) & add `get_customer_order_detail`, `cancel_order_by_customer`, `cancel_order_by_admin`; apply `refund_pending` on cancelled/rejected `paid` orders (never `refunded`; `COD` unchanged) |
| `backend/app/services/payment_service.py` | Add `mark_refund_pending(db, order)` (handling `'paid'`/`'completed'` `Payment` rows) and `confirm_refund(db, order_id, provider_refund_id, note)` verifying `Order.paymentStatus == 'refund_pending'` and stripped `providerRefundId` (`>= 3` chars), updating or inserting a `'refunded'` `Payment` record before setting `Order.paymentStatus = 'refunded'` |
| `backend/app/services/insight_service.py` | Update `get_farmer_dashboard` revenue filter from `status != "cancelled"` to `status.notin_(["cancelled", "rejected"])` |
| `backend/app/routers/customers.py` | Add optional `status` filter on `GET /api/customer/orders`; add `GET /api/customer/orders/{id}` and `POST /api/customer/orders/{id}/cancel` (`data: Optional[CustomerCancelRequest] = Body(default=None)`) |
| `backend/app/routers/farmers.py` | Pass `current_user` into `OrderService.update_order_status` for farmer ownership & transition validation |
| `backend/app/routers/orders.py` | Pass `current_user` into `OrderService.update_order_status`; enrich `GET /api/orders` response consistently |
| `backend/app/routers/admin.py` | Add `POST /api/admin/orders/{id}/cancel` (`require_admin`, trimmed mandatory reason); enrich `GET /api/admin/orders` output with `items`, `paymentStatus`, `cancellationReason` |
| `backend/app/routers/payments.py` | Add `POST /api/payments/refund/confirm` (`require_admin` + non-whitespace `providerRefundId` verification) |
| `backend/sql/schema.sql` | Align `order_items` (`unitPrice`, `subtotal`), add `orders.cancellationReason`, add `'refund_pending'` in `orders.paymentStatus`, and add `order_status_events` table DDL |
| `backend/test_api.py` | Extend automated suite: customer order history (`<2s` timing check + `items` + `timeline`), order detail, Farmer #1 product transitions vs Farmer #2 `403` ownership test, invalid transitions, role-scoped cancel rules (including optional body and whitespace rejection across all routes), `refund_pending -> refunded` (with and without pre-existing `Payment` row), and COD no-refund |
| `backend/README.md` | Document extended/new order tracking, cancellation, and refund confirmation endpoints |

### Flutter Client (`lib/` & `test/`)

| File | Planned Change |
|---|---|
| `lib/core/network/api_endpoints.dart` | Add `customerOrderById(id)`, `customerOrderCancel(id)`, `adminOrderCancel(id)`, `paymentRefundConfirm` |
| `lib/models/models.dart` | Add `CustomerOrder`, `CustomerOrderItem`, `OrderTimelineStep` classes (`timeline` defaulting to `[]`) and status/payment helpers |
| `lib/services/order_service.dart` | Add `getCustomerOrderById(orderId)` and `cancelCustomerOrder(orderId, {reason})`; update `updateOrderStatus(orderId, status, {reason})` |
| `lib/services/admin_service.dart` | Add `cancelAdminOrder(orderId, reason)` and `confirmOrderRefund(orderId, providerRefundId, {note})` |
| `lib/services/api_service.dart` | Expose the new `OrderService` and `AdminService` methods on `ApiService` facade |
| `lib/screens/main_shell_screen.dart` | Add `AppView.customerOrders`; route customer bottom-nav index `2` (`Orders`) strictly when `_activeRole == AppRole.customer` (preserving `farmer` and `admin`); wire post-checkout order-tracking navigation callback |
| `lib/screens/customer_home_screen.dart` | Forward post-checkout tracking callback to `CustomerCartSheet.show(...)` |
| `lib/widgets/customer_cart_sheet.dart` | Add `"Track Order"` / `"View Orders"` shortcut button in checkout confirmation dialog passing placed order ID |
| `lib/screens/customer_orders_screen.dart` | **NEW**: Customer Order History screen with `AgriSmartAppBar`, `AgriSmartBottomNav`, status filter chips (`All`, `Active`, `Delivered`, `Cancelled / Rejected`), pull-to-refresh, item summary cards (order ID, date, products, qty, price, total, order status & payment status badges), empty/error states |
| `lib/screens/customer_order_detail_screen.dart` | **NEW**: Order Tracking detail screen with 15s `Timer.periodic` polling for non-terminal orders, immediate pause/resume via `WidgetsBindingObserver`, `ModalRoute.secondaryAnimation` listener, and explicit pause/resume around modal dialogs/navigation (without modifying `lib/main.dart`), pull-to-refresh, item-by-item breakdown, delivery/payment/refund details, `OrderTimelineWidget`, and `Pending`-only customer Cancel button with confirmation dialog |
| `lib/widgets/order_timeline_widget.dart` | **NEW**: Vertical timeline widget rendering `Pending -> Confirmed -> Processing -> Shipped -> Delivered` stages and separate `Cancelled` / `Rejected` terminal branches using `AppColors` |
| `lib/widgets/farmer_orders_sheet.dart` | Load `ApiService().getAllOrders()` when opened by `admin` and `ApiService().getFarmerOrders()` when opened by `farmer`; add `"Start Processing"` (`confirmed -> processing`), switch `"Reject"` (`pending`) to `'rejected'`, style `'processing'`/`'rejected'`/`'cancelled'` badges distinctly, and expose admin cancel dialog with mandatory trimmed reason on `Pending`/`Confirmed`/`Processing` |
| `test/api_client_test.dart` | Assert new `ApiEndpoints` URLs and service delegations |
| `test/order_tracking_test.dart` | **NEW**: Deterministic offline tests (mocked `OrderService` / `Dio` adapter) for `CustomerOrdersScreen`, `CustomerOrderDetailScreen` / `OrderTimelineWidget`, `FarmerOrdersSheet` (farmer vs admin `getAllOrders()` + `Start Processing` + `Reject` + admin cancel), 15s polling immediate pause/resume on background/dialog/route transition and terminal stop, and `320px`–`412px` responsive checks |
| `README.md` | Document Customer Order History & Live Order Tracking screen and workflow |

## API Contracts & Frontend Integration

- Full OpenAPI 3.0 endpoint & schema definitions are specified in [order-tracking-api.yaml](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/contracts/order-tracking-api.yaml) (`CustomerOrderSummary`, `CustomerOrderDetail`, `ErrorEnvelope` matching FastAPI `{"detail": ...}`, and optional `POST /cancel` body).
- Entity schemas, transition table, payment/refund upsert rules, and timeline shapes are defined in [data-model.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/data-model.md).
- Validation & end-to-end walkthrough steps are captured in [quickstart.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/quickstart.md).

## Testing Requirements

1. **Backend (`backend/test_api.py`)**:
   - Customer order history (`< 2.0s` `SC-001` timing assertion) includes `items`, `paymentStatus`, `createdAt`, `orderNumber`, `timeline`, sorted newest-first, isolated per customer (`403` on cross-customer detail/cancel).
   - Sequential farmer fulfillment (`Pending -> Confirmed -> Processing -> Shipped -> Delivered`) using a Farmer #1-owned product (e.g., `productId=4`), explicit `403` verification when Farmer #1 attempts to update Farmer #2's `productId=7` order, farmer `Reject -> rejected` on `Pending`, and rejection of invalid jumps (`Pending -> Shipped`, terminal transitions).
   - Role cancellation boundaries: customer cancel allowed on `Pending` including empty body (`400` on `Confirmed+`); farmer cancel/reject allowed only on `Pending`; admin cancel allowed on `Pending`/`Confirmed`/`Processing` only with non-whitespace reason across both `/api/admin/orders/{id}/cancel` and `/api/farmer/orders/{id}/status` (`422`/`400` if blank/whitespace) and blocked on `Shipped`/`Delivered` (`400`).
   - Payment separation: cancelled/rejected `paid` `UPI` order sets `paymentStatus='refund_pending'` (not `'refunded'`) until `POST /api/payments/refund/confirm` supplies non-whitespace `providerRefundId` (tested both with an existing `Payment` row and with no pre-existing `Payment` row); unpaid `COD` order remains `'pending'` without entering `'refund_pending'`.
2. **Flutter (`flutter analyze` + `flutter test`)**:
   - Zero analyzer warnings/errors (`analysis_options.yaml`).
   - Unit assertions for new `ApiEndpoints` paths and `OrderService`/`AdminService` methods.
   - Deterministic offline widget tests (mocked `OrderService`/`Dio` adapter, zero live `127.0.0.1` calls) for `OrderTimelineWidget` (active stages, completed timestamps, legacy null timestamps, `Cancelled` vs `Rejected`, `Refund Pending` vs `COD`), `CustomerOrdersScreen` filters/cards, `CustomerOrderDetailScreen` `Pending`-only cancel visibility & immediate 15s polling pause/resume/stop on background/dialog/route transition/terminal status, `FarmerOrdersSheet` admin (`getAllOrders()`) vs farmer (`getFarmerOrders()`), `Start Processing` & `Reject`, and overflow-free rendering across `320px`–`412px` widths.

## Project Structure

### Documentation (this feature)

```text
specs/001-customer-order-tracking/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── order-tracking-api.yaml
├── checklists/
│   └── requirements.md
└── spec.md
```

**Structure Decision**: Reuse AgriSmart's existing Flutter + FastAPI dual-stack repository structure (`lib/`, `test/`, `backend/`) with zero new dependencies and backwards-compatible schema/API extensions.

## Complexity Tracking

> No Constitution Check violations; no special complexity exceptions required.
