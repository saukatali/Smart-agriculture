# Implementation Plan: Customer Order History and Live Order Tracking

**Branch**: `001-customer-order-tracking` | **Date**: 2026-12-02 | **Spec**: [spec.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/spec.md)

**Input**: Feature specification from `/specs/001-customer-order-tracking/spec.md`

## Summary

Extend AgriSmart's existing Flutter client and FastAPI/MySQL/TiDB backend to deliver Customer Order History and Live Order Tracking with minimal, backwards-compatible changes and **zero new dependencies**. Reuses existing `Order`, `OrderItem`, `Payment`, `Notification`, `OrderService`, `PaymentService`, `ApiClient`, `ApiEndpoints`, `MainShellScreen`, and `AppColors`/`AppTheme`, while adding:
1. Chronological milestone persistence (`order_status_events`), nullable `orders.cancellationReason`, ORM mapping fix for `orders.itemsJson`, `seeder.py` `order_items` seeding, `payments.refundId` / unique-index migration checks, and legacy-order timeline/item fallback (with strict farmer-product item filtering on legacy mixed-farmer rows).
2. Backend-enforced role/state-transition validation (`Pending -> Confirmed -> Processing -> Shipped -> Delivered` restricted to the owning `farmer` only, farmer `Reject -> rejected`, `customer`-role-restricted `Pending -> Cancelled`, dedicated admin `Pending|Confirmed|Processing -> Cancelled` with trimmed reason), server-side `Product.pricePerKg` / `isAvailable` / stock checkout pricing & missing-product rejection, both `COD` & `UPI` starting `paymentStatus='pending'`, signed capture/refund webhooks (with HTTP `200` `duplicate: true` idempotent retries and `409` conflict guards), and exclusion of `cancelled`/`rejected` orders from farmer revenue and admin GMV.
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
| **III. Role-Based Security & Credential Hygiene (NON-NEGOTIABLE)** | Customer reads enforce `customerId == current_user.id` and cancellation strictly enforces `role == 'customer'` + `customerId`. Farmer endpoints strictly enforce `require_role(["farmer"])` with no admin bypass, `order.farmerId == current_user.id` (rejecting unassigned/foreign orders), and farmer-only item filtering on legacy orders. Admin cancellation uses `/api/admin/orders/{id}/cancel` (`require_admin` + trimmed reason); both `COD` & `UPI` start `'pending'`; only signed webhooks mark payments `'paid'` or `'refunded'`; `/api/payments/refund/confirm` logs audit reference returning `501` keeping `'refund_pending'`; duplicate webhook retries safely ACK `200`. | PASS |
| **IV. End-to-End Verification & Testing Discipline** | `backend/test_api.py` runs strictly against isolated `agrismart_test` (fail-closed guard against `agrisokat`) covering history items, tracking timeline, server-side checkout pricing & deleted/excessive/unavailable checks, Farmer #1 vs Farmer #2 ownership (`403`), legacy mixed-farmer item isolation, strict `admin`/`customer` `403` across all farmer routes, duplicate `200` + concurrency capture/refund webhooks, `501` refund safety, unique-index migration + duplicate abort guard, Admin GMV exclusion, and `<2s` `SC-001`. Flutter `flutter analyze --no-pub` + `flutter test --no-pub` verify offline UI & polling cleanly. | PASS |
| **V. UI Consistency & Cloud/Local Simplicity** | Uses `AppColors`, `AppTheme.lightTheme`, `AgriSmartAppBar`, `AgriSmartBottomNav`, `CropVisualWidget`, and `ProductImageResolver` inside `maxWidth: 440`. Zero extra infra beyond existing REST polling. | PASS |
| **VI. Living Documentation & Contract Discoverability** | OpenAPI contract documented in [order-tracking-api.yaml](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/contracts/order-tracking-api.yaml); FastAPI route metadata, `backend/sql/schema.sql`, `backend/README.md`, and `README.md` updated in sync. | PASS |

*Post-Design Re-Check*: Zero violations; no Complexity Tracking exceptions needed.

## Database Migration & Backwards-Compatibility Strategy

1. **New Table (`order_status_events`)**:
   - Defined as SQLAlchemy model `OrderStatusEvent` (`backend/app/models/order.py`), exported in `backend/app/models/__init__.py`, and created automatically at app startup by `Base.metadata.create_all(bind=engine)` on both local MySQL and TiDB Cloud.
   - Matching `CREATE TABLE IF NOT EXISTS order_status_events ...` added to [schema.sql](file:///d:/agre_smart_fast/backend/sql/schema.sql).
2. **Existing `orders` Table Extensions (`cancellationReason` & `itemsJson` Fix)**:
   - Add nullable `cancellationReason = Column(Text, nullable=True)` and fix `itemsJson = Column(Text, nullable=True)` on `Order` (`backend/app/models/order.py`) and in [schema.sql](file:///d:/agre_smart_fast/backend/sql/schema.sql).
   - Add an idempotent startup schema-sync helper `ensure_order_tracking_columns(engine)` in [connection.py](file:///d:/agre_smart_fast/backend/app/database/connection.py) (invoked in [main.py](file:///d:/agre_smart_fast/backend/app/main.py) `lifespan` after `create_all`): queries `information_schema.columns` and `information_schema.statistics` scoped strictly to `table_schema = DATABASE()` to add missing columns (`orders.cancellationReason`, `orders.itemsJson`, `order_items.unitPrice`/`subtotal` backfilling `price`/`total`, `payments.refundId`/`refundActorUserId`/`refundNote`/`refundConfirmedAt`), extend status ENUMs, and add `uq_payments_paymentId` & `uq_payments_refundId` unique indexes (inspecting duplicates beforehand and aborting safely without modifying or deleting rows if duplicates exist).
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
| `backend/app/models/order.py` | Add `cancellationReason` (`Text`, nullable), fix `itemsJson = Column(LONGTEXT/Text, nullable=True)`, add `status_events` relationship on `Order`, and add `OrderStatusEvent` model |
| `backend/app/models/payment.py` | Add unique `paymentId` & `refundId` columns plus `refundActorUserId`, `refundNote`, `refundConfirmedAt` audit columns |
| `backend/app/models/__init__.py` | Export `OrderStatusEvent` so `Base.metadata.create_all` registers it |
| `backend/app/dependencies/authentication.py` | Enforce strict `require_role` matching (no automatic admin bypass on farmer routes) and normalized `require_admin` |
| `backend/app/database/seeder.py` | Seed matching `order_items` (`unitPrice`, `subtotal`) and initial `'pending'` `order_status_events` rows for seeded orders (`1..5`) |
| `backend/app/database/connection.py` | Add idempotent `ensure_order_tracking_columns(engine)` inspecting `information_schema.columns` & `information_schema.statistics` (`table_schema = DATABASE()`), backfilling legacy items, extending ENUMs, and safely adding `paymentId`/`refundId` unique indexes (aborting cleanly without data loss if duplicate IDs exist) |
| `backend/app/main.py` | Call `ensure_order_tracking_columns(engine)` in `lifespan` right after `Base.metadata.create_all` |
| `backend/app/schemas/order.py` | Add `OrderItemDetail`, `OrderTimelineStepResponse`, `OrderStatusEventResponse`, `CustomerCancelRequest`, `AdminCancelRequest`, `RefundConfirmRequest`, `PaymentCaptureWebhookRequest`, `RefundWebhookRequest`, and `OrderCreate.sanitize_direct_item` (stripping client price overrides and rejecting invalid quantities) |
| `backend/app/services/order_service.py` | Centralize server-side product pricing/stock validation (for cart, direct-item, and missing products without fake `farmerId`), reject mixed-farmer carts, filter farmer order reads per product ownership (`get_farmer_orders`), enforce strict role/ownership/state transitions (`customer`-role cancel check, `farmer`-only fulfillment, admin-only via admin route), record `OrderStatusEvent`, and queue `refund_pending` on cancelled/rejected `paid` orders |
| `backend/app/services/payment_service.py` | Record `'pending'` payment intent only (`/record`), apply signed capture webhooks (`apply_verified_capture_webhook`) transitioning `'pending'/'failed' -> 'paid'`, handle `'paid' -> 'refund_pending'`, enforce `refundId` audit log with `501` in `confirm_refund`, apply signed refund webhooks (`apply_verified_provider_webhook`) `'refund_pending' -> 'refunded'`, and safely ACK exact duplicate retries (`HTTP 200`, `duplicate: true`) with `with_for_update()` + `IntegrityError` protection |
| `backend/app/services/insight_service.py` | Exclude `'cancelled'` & `'rejected'` from farmer dashboard revenue AND Admin GMV (`get_admin_metrics`, removing `'₹84.2L'` fallback and returning `'₹0'` / `0.0` when empty) |
| `backend/app/routers/customers.py` | Add optional `status` filter on `GET /api/customer/orders`; add `GET /api/customer/orders/{id}` and strict `role == 'customer'` + ownership-enforced `POST /api/customer/orders/{id}/cancel` (`data: Optional[CustomerCancelRequest] = Body(default=None)`) |
| `backend/app/routers/farmers.py` | Protect all `/api/farmer/*` routes strictly with `require_farmer = require_role(["farmer"])` (`403` for admin/customer) and pass `current_user` into `OrderService.update_order_status` |
| `backend/app/routers/orders.py` | Pass `current_user` with `allow_admin_cancel=False` into `OrderService.update_order_status`; enrich `GET /api/orders` customer branch |
| `backend/app/routers/admin.py` | Add `POST /api/admin/orders/{id}/cancel` (`require_admin`, trimmed mandatory reason); enrich `GET /api/admin/orders` output with `items`, `paymentStatus`, `cancellationReason` |
| `backend/app/routers/payments.py` | Keep `POST /api/payments/record` `'pending'`-only; add HMAC-SHA256 `_verify_webhook_signature`, idempotent `POST /api/payments/webhook/capture`, `POST /api/payments/refund/confirm` (`require_admin`, `501`), and idempotent `POST /api/payments/webhook/refund` |
| `backend/sql/schema.sql` | Align `order_items` (`unitPrice`, `subtotal`), add `orders.cancellationReason`, extend ENUMs, and add `order_status_events` + unique `payments.paymentId`/`refundId` keys |
| `backend/test_api.py` | Run strictly against isolated `agrismart_test` (refusing `agrisokat`); verify unique-index migration + duplicate abort guard, strict farmer auth, server pricing & missing-product/mixed-farmer guards, idempotent & concurrent capture/refund webhooks, `501` refund confirm, role transitions/cancellations, and Admin GMV |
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

1. **Backend (`backend/test_api.py` on isolated `agrismart_test` only)**:
   - Startup migration & schema safety: `ensure_order_tracking_columns` column/ENUM upgrade, `uq_payments_paymentId` & `uq_payments_refundId` unique indexes, and duplicate-value safe abort preserving existing rows.
   - Server-side checkout validation: DB `Product.pricePerKg` enforcement (direct & stale cart price tampering immune), quantity `> 0`, `isAvailable`, stock limits, deleted cart product `400` refusal (`farmerId=None`, no fake `1`), and mixed-farmer cart `400` rejection.
   - Customer order history (`< 2.0s` `SC-001` timing assertion), farmer-only product filtering on legacy mixed-farmer orders, and cross-customer `403` isolation.
   - Strict role separation: all `/api/farmer/*` routes reject `admin`/`customer` (`403`); `/api/customer/orders/{id}/cancel` enforces `role == 'customer'` + `customerId` ownership (`403` for assigned farmer/admin/other customers, `400` once `confirmed`/`shipped`); admin cancel requires `/api/admin/orders/{id}/cancel` with trimmed reason (`>= 3` chars) and blocks `shipped`/`delivered`; Admin GMV excludes `cancelled`/`rejected` and returns `0` / `"₹0"` when empty.
   - Payment & refund safety: both `COD` & `UPI` start `'pending'`; `/api/payments/record` keeps `'pending'`; only signed `/api/payments/webhook/capture` marks `'paid'`; sequential & concurrent exact duplicate capture/refund retries return `200` (`duplicate: true`) with zero duplicate records/notifications (`409` on conflicting IDs); manual `/api/payments/refund/confirm` returns `501` keeping `'refund_pending'`; only signed `/api/payments/webhook/refund` marks `'refunded'`.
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
