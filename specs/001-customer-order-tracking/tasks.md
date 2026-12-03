---

description: "Granular, layer-separated, sequential task list with per-task acceptance criteria for Customer Order History and Live Order Tracking"
---

# Tasks: Customer Order History and Live Order Tracking

**Input**: Design documents from `/specs/001-customer-order-tracking/`
**Prerequisites**: [plan.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/plan.md), [spec.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/spec.md), [research.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/research.md), [data-model.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/data-model.md), [order-tracking-api.yaml](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/contracts/order-tracking-api.yaml), [quickstart.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/quickstart.md)

**Tests**: Automated backend (`backend/test_api.py`) and Flutter (`flutter analyze`, `flutter test`) tasks are included per [constitution.md](file:///d:/agre_smart_fast/.specify/memory/constitution.md) Principle IV and [plan.md](file:///d:/agre_smart_fast/specs/001-customer-order-tracking/plan.md).

**Organization**: Tasks are grouped by user story (`US1` -> `US2` -> `US3`) and explicitly separated across `[Database]`, `[Backend]`, `[API]`, `[Flutter]`, `[Tests]`, and `[Docs]` layers, with concrete acceptance criteria for every task.

## Format: `[ID] [P?] [Story] [Layer] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Maps task to user story (`[US1]`, `[US2]`, `[US3]`)
- **[Layer]**: Explicit responsibility tag (`[Database]`, `[Backend]`, `[API]`, `[Flutter]`, `[Tests]`, `[Docs]`, `[Verification]`)
- Every task lists exact repository file path(s) and an explicit **Acceptance** criterion

---

## Phase 1: Setup (Baseline & Endpoint Registry)

**Purpose**: Verify baseline tests pass cleanly before edits and register new API routes on the mobile client.

- [X] T001 [Verification] Run baseline suites (`backend/.venv/Scripts/python backend/test_api.py`, `flutter analyze`, `flutter test`) against `backend/test_api.py` and `test/`
  - **Acceptance**: All pre-existing backend API checks and Flutter tests/analyzer pass with zero failures before feature changes start.
- [X] T002 [P] [Flutter] Add `customerOrderById(id)`, `customerOrderCancel(id)`, `adminOrderCancel(id)`, and `paymentRefundConfirm` URL getters in `lib/core/network/api_endpoints.dart` per `contracts/order-tracking-api.yaml`
  - **Acceptance**: All four getters resolve under `baseUrl` (`/api/customer/orders/{id}`, `/api/customer/orders/{id}/cancel`, `/api/admin/orders/{id}/cancel`, `/api/payments/refund/confirm`) and honor `customBaseUrl` / `--dart-define=API_BASE_URL` without changing existing endpoints.

---

## Phase 2: Foundational (Database, Schemas & Core Plumbing)

**Purpose**: Establish backwards-compatible database schema extensions, seeding alignment, Pydantic contracts, Flutter models, and initial `OrderStatusEvent` logging before user-story implementation.

**⚠️ CRITICAL**: Complete Phase 2 before starting `US1`, `US2`, or `US3`.

- [X] T003 [Database] Add `Order.cancellationReason` (`Text`, nullable), map `Order.itemsJson = Column(Text, nullable=True)`, add `status_events` relationship on `Order`, create `OrderStatusEvent` (`OrderStatusEvent.id`, `OrderStatusEvent.orderId`, `OrderStatusEvent.status`, `OrderStatusEvent.actorUserId`, `OrderStatusEvent.actorRole`, `OrderStatusEvent.note`, `OrderStatusEvent.createdAt`) in `backend/app/models/order.py`, and export `OrderStatusEvent` in `backend/app/models/__init__.py` per `data-model.md`
  - **Acceptance**: `Order` preserves all existing mapped columns (`Order.id`, `Order.orderNumber`, `Order.customerId`, `Order.farmerId`, `Order.totalAmount`, `Order.status`, `Order.deliveryAddress`, `Order.paymentMethod`, `Order.paymentStatus`, `Order.itemsJson`, `Order.customerName`, `Order.customerMobile`, `Order.createdAt`, `Order.updatedAt`), `OrderStatusEvent` defines a `CASCADE` FK to `orders.id`, and `Base.metadata.create_all(bind=engine)` registers `order_status_events`.
- [X] T004 [P] [Database] Update `backend/app/database/seeder.py` to seed matching `order_items` (`OrderItem.orderId`, `OrderItem.productId`, `OrderItem.productName`, `OrderItem.quantity`, `OrderItem.unitPrice`, `OrderItem.subtotal`) and initial `'pending'` `order_status_events` (`OrderStatusEvent.orderId`, `OrderStatusEvent.status`, `OrderStatusEvent.actorRole`, `OrderStatusEvent.note`) rows alongside seeded `orders` (`1..5`) per `data-model.md` (depends on T003)
  - **Acceptance**: Running `seed_database_if_empty()` on a fresh MySQL/TiDB database inserts seeded orders (`1..5`), their `order_items`, and initial `order_status_events` without SQL errors while staying idempotent.
- [X] T005 [P] [Database] Align `order_items` columns (`unitPrice`, `subtotal` replacing `price`/`total`), add `orders.cancellationReason`, add `'refund_pending'` enum states, add unique keys (`uq_payments_paymentId`, `uq_payments_refundId`) & audit columns on `payments`, and add `CREATE TABLE IF NOT EXISTS order_status_events` DDL in `backend/sql/schema.sql` per `data-model.md`
  - **Acceptance**: `backend/sql/schema.sql` executes cleanly in MySQL 8.0 / TiDB Cloud and matches ORM column names, unique indexes, and types (`utf8mb4`).
- [X] T006 [Database] Implement idempotent `ensure_order_tracking_columns(engine)` checking `information_schema.columns` and `information_schema.statistics` scoped with `table_schema = DATABASE()` for `orders` (`cancellationReason`, `itemsJson`, ENUMs), `order_items` (`unitPrice`/`subtotal` backfill), and `payments` (`refundId`, audit columns, ENUMs, and duplicate-safe unique index creation for `uq_payments_paymentId` & `uq_payments_refundId`) in `backend/app/database/connection.py` (depends on T003)
  - **Acceptance**: Running `ensure_order_tracking_columns(engine)` adds missing columns/unique indexes safely only in the active `DATABASE()` schema, aborts safely without deleting/altering rows if duplicate payment/refund IDs exist, is idempotent, and preserves all existing rows.
- [X] T007 [Database] Invoke `ensure_order_tracking_columns(engine)` inside `lifespan` immediately after `Base.metadata.create_all(bind=engine)` in `backend/app/main.py` (depends on T006)
  - **Acceptance**: FastAPI app startup creates `order_status_events` and runs `ensure_order_tracking_columns(engine)` on both local MySQL and TiDB Cloud without blocking health probes if DB is unreachable.
- [X] T008 [P] [Backend] Add `OrderItemDetail`, `OrderTimelineStepResponse`, `OrderStatusEventResponse`, `CustomerCancelRequest`, `AdminCancelRequest`, `RefundConfirmRequest`, `PaymentCaptureWebhookRequest`, and `RefundWebhookRequest` (with stripped non-whitespace `@field_validator` checks), add `OrderCreate.sanitize_direct_item` (stripping client price overrides & rejecting non-positive quantities), and update `OrderStatusUpdate` and `OrderResponse` in `backend/app/schemas/order.py` per `contracts/order-tracking-api.yaml` and `data-model.md`
  - **Acceptance**: Pydantic v2 rejects empty/whitespace admin reasons & provider IDs and non-positive `directItem` quantities with `422`, while ignoring client price overrides on `OrderCreate`.
- [X] T009 [Backend] Update `OrderService.create_order` to validate items against DB `Product` (`pricePerKg`, `isAvailable`, `availableQuantity`, missing-product rejection, single-farmer enforcement), initialize both `COD` & `UPI` with `paymentStatus='pending'`, and insert an initial `'pending'` `OrderStatusEvent` alongside `Order` and `OrderItem` rows in `backend/app/services/order_service.py` per `data-model.md` (depends on T003)
  - **Acceptance**: Every newly created order starts in `status='pending'` and `paymentStatus='pending'`, uses trusted server-side prices/totals, commits an initial `'pending'` `OrderStatusEvent`, and creates a farmer `Notification`.
- [X] T010 [P] [Flutter] Add `CustomerOrderItem`, `OrderTimelineStep`, and `CustomerOrder` models (`timeline` defaulting to `[]` if omitted on list summaries, plus `isTerminal`, `isActive`, `canCustomerCancel`, and `refundStatusLabel` helpers) in `lib/models/models.dart` matching `data-model.md` (`Order.*`, `OrderItem.*`, `OrderStatusEvent.*`)
  - **Acceptance**: Models deserialize camel/snake JSON safely with null-safe fallbacks for legacy orders and expose helpers distinguishing `refund_pending` vs `refunded` vs unpaid `COD`.

**Checkpoint**: Database schema, migration safety, contracts, and models are ready for incremental story delivery.

---

## Phase 3: User Story 1 - View Customer Order History List (Priority: P1) 🎯 MVP

**Goal**: Signed-in customers open the bottom-navigation `Orders` tab or post-checkout shortcut to see all their orders newest-first with order ID, order date, ordered products, quantities, prices, total amount, independent payment status, and order status badge.

**Independent Test**: Authenticate as a customer with existing and newly placed orders, call `GET /api/customer/orders` and tap the `Orders` tab, and verify only that customer's orders appear with complete item details and statuses.

### Backend & API Tasks (US1)

- [X] T011 [US1] [Backend] Implement `OrderService._serialize_order_items` (reading `OrderItem.*` snapshots, enriching `unit`/`primaryImage` from `Product` when available, and falling back safely to parsing `Order.itemsJson` if `Order.items` is empty) and `OrderService._serialize_customer_order` (`Order.id`, `Order.orderNumber`, `Order.customerId`, `Order.farmerId`, `Order.totalAmount`, `Order.status`, `Order.deliveryAddress`, `Order.paymentMethod`, `Order.paymentStatus`, `Order.cancellationReason`, `Order.createdAt`, `Order.updatedAt`, and optional `timeline` defaulting to `[]` until `T019`) with optional `status_filter` in `OrderService.get_customer_orders` in `backend/app/services/order_service.py` per `data-model.md` (depends on T009)
  - **Acceptance**: `get_customer_orders` returns `CustomerOrderSummary`-compatible dicts scoped strictly to `Order.customerId == customer_id` newest-first, includes `items` for both `order_items`-backed and legacy `itemsJson`-only seeded orders, and preserves all legacy top-level keys (`id`, `orderNumber`, `totalAmount`, `status`, `deliveryAddress`, `paymentMethod`, `createdAt`).
- [X] T012 [US1] [API] Update `GET /api/customer/orders` (adding optional `status` query parameter and returning `CustomerOrderSummary` payloads scoped to `current_user.id`) in `backend/app/routers/customers.py` per `contracts/order-tracking-api.yaml` (depends on T011)
  - **Acceptance**: Authenticated customer receives `200 OK` matching `CustomerOrderSummary` (`items`, `paymentStatus`, `farmerName`, optional `timeline`); unauthenticated calls return `401`.
- [X] T013 [P] [US1] [API] Keep `GET /api/orders` customer branch consistent with enriched `OrderService.get_customer_orders` output in `backend/app/routers/orders.py` (depends on T011)
  - **Acceptance**: Customers calling `/api/orders` receive the same enriched item list and `paymentStatus` while farmer calls continue calling `OrderService.get_farmer_orders`.

### Flutter Frontend Tasks (US1)

- [X] T014 [P] [US1] [Flutter] Create `CustomerOrdersScreen` rendering newest-first order cards (order ID `orderNumber`, formatted `createdAt`, product names, quantities, unit/line prices, `totalAmount`, order status badge, independent payment status badge), `RefreshIndicator`, empty state, and retryable error banner using `AppColors`/`AppTheme` in `lib/screens/customer_orders_screen.dart` (depends on T010)
  - **Acceptance**: Screen renders cleanly inside the `440px` shell (`320px`–`412px` widths without overflow), preserves already loaded data on refresh error, and uses `OrderService().getCustomerOrders()`.
- [X] T015 [US1] [Flutter] Add `AppView.customerOrders` and route bottom-navigation tab index `2` (`Orders`) to `CustomerOrdersScreen` strictly when `_activeRole == AppRole.customer` in `lib/screens/main_shell_screen.dart` (depends on T014)
  - **Acceptance**: Tapping `Orders` (index `2`) when `_activeRole == AppRole.customer` opens `CustomerOrdersScreen`, while `AppRole.farmer` and `AppRole.admin` keep their existing navigation behavior unchanged.
- [X] T016 [US1] [Flutter] Add `"View My Orders"` / `"Track Order"` action in checkout confirmation dialog across `lib/widgets/customer_cart_sheet.dart`, `lib/screens/customer_home_screen.dart`, and `lib/screens/main_shell_screen.dart` (depends on T015)
  - **Acceptance**: After successful checkout, tapping `"Track Order"` closes the dialog and navigates directly to the customer's Orders view (preserving existing `"OK"` dismissal and cart-count refresh).

### Automated Tests (US1)

- [X] T017 [P] [US1] [Tests] Add backend automated tests verifying enriched `GET /api/customer/orders` (items from `order_items` and legacy `itemsJson` fallback, quantities, prices, `paymentStatus`, newest-first order, cross-customer isolation, and response time `< 2.0s` for `SC-001`) in `backend/test_api.py`
  - **Acceptance**: Running `backend/.venv/Scripts/python backend/test_api.py` verifies `GET /api/customer/orders` completes under `2.0s` and passes all item, sorting, and isolation assertions on local MySQL without breaking existing checkout or marketplace checks.
- [X] T018 [P] [US1] [Tests] Add unit tests for new `ApiEndpoints` routes in `test/api_client_test.dart` and offline widget tests (mocked `OrderService`) for `CustomerOrdersScreen` (list rendering, empty state, error retry, `320px`–`412px` width) in `test/order_tracking_test.dart`
  - **Acceptance**: `flutter test` passes all new and existing unit/widget assertions offline with zero `flutter analyze` warnings.

**Checkpoint**: User Story 1 (MVP Order History) is independently usable and testable end-to-end.

---

## Phase 4: User Story 2 - Live Order Tracking Timeline & Farmer Processing Flow (Priority: P2)

**Goal**: Customers open any order to inspect item breakdown and a 5-stage tracking timeline (`Pending -> Confirmed -> Processing -> Shipped -> Delivered`, plus distinct `Cancelled`/`Rejected` terminal states) updated automatically every 15 seconds while visible and active; farmers gain `Start Processing` and `Reject -> rejected` enforced by the backend.

**Independent Test**: Open a customer order detail screen, advance status from farmer UI (`Confirm Order -> Start Processing -> Mark Shipped -> Mark Delivered`, or `Reject`), verify 15s polling updates when active, pauses immediately on background/route transition/dialogs, stops when terminal, and renders legacy orders without fabricated timestamps.

### Backend & API Tasks (US2)

- [X] T019 [US2] [Backend] Implement `OrderService.build_order_timeline` (5-stage sequence + separate `cancelled`/`rejected` terminal branches + legacy `Order.createdAt`/`Order.updatedAt` fallback with `timestamp: null` for unrecorded intermediate steps), populate `timeline` in `_serialize_customer_order` (both detail and summary list), and add `OrderService.get_customer_order_detail` (`Order.customerId == customer_id` ownership check) in `backend/app/services/order_service.py` per `data-model.md` (depends on T011)
  - **Acceptance**: `get_customer_order_detail` returns `404` when missing, `403` when owned by another customer, full `OrderItem` breakdown, and a deterministic `CustomerOrderDetail` `timeline` array for both new and legacy orders (`_serialize_customer_order` also populates `timeline` on `GET /api/customer/orders`).
- [X] T020 [US2] [Backend] Implement centralized role-scoped transition validation (`pending->confirmed->processing->shipped->delivered` restricted to owning `farmer` only; farmer `pending->rejected|cancelled`; customer `pending->cancelled` requiring `role=='customer'` & `order.customerId==actor_user.id` on customer cancel; admin `pending|confirmed|processing->cancelled` via `/api/admin/orders/{id}/cancel` with trimmed non-empty `cancellationReason` >= 3 chars) and strict farmer role/ownership enforcement (`Order.farmerId == actor_user.id` non-null) in `backend/app/services/order_service.py` and `backend/app/dependencies/authentication.py` per `data-model.md` (depends on T019)
  - **Acceptance**: Valid transitions persist `Order.status` and append an `OrderStatusEvent`; skipped steps, terminal edits, cross-farmer updates, admin attempts on `/api/farmer/*` or `/api/orders/{id}/status`, farmer/admin attempts on `/api/customer/orders/{id}/cancel`, and missing admin reasons raise `400`/`403` without mutating DB state.
- [X] T021 [P] [US2] [Backend] Update `InsightService.get_farmer_dashboard` and `InsightService.get_admin_metrics` revenue/GMV queries to exclude `'rejected'` alongside `'cancelled'` (`notin_(["cancelled", "rejected"])`) and remove the hardcoded `₹84.2L` fallback in `backend/app/services/insight_service.py`
  - **Acceptance**: Farmer total revenue and Admin GMV exclude cancelled and rejected orders and compute real DB totals (returning `0.0` / `'₹0'` when empty).
- [X] T022 [US2] [API] Add `GET /api/customer/orders/{id}` endpoint returning single `CustomerOrderDetail` and `timeline` in `backend/app/routers/customers.py` per `contracts/order-tracking-api.yaml` (depends on T019)
  - **Acceptance**: Returns `200 OK` with `{"success": true, "order": ...}` matching `CustomerOrderDetail` for owning customer and FastAPI `HTTPException` (`{"detail": ...}`) `403`/`404` otherwise.
- [X] T023 [P] [US2] [API] Pass `current_user` and optional `data.reason` into `OrderService.update_order_status` in `backend/app/routers/farmers.py` and `backend/app/routers/orders.py` (depends on T020)
  - **Acceptance**: Both `PUT /api/farmer/orders/{id}/status` and `PUT /api/orders/{id}/status` enforce role ownership, state transitions, and mandatory admin cancellation reason on every status update.

### Flutter Frontend Tasks (US2)

- [X] T024 [P] [US2] [Flutter] Add `getCustomerOrderById(int orderId)` and optional `String? reason` on `updateOrderStatus` in `lib/services/order_service.dart`, and expose `getCustomerOrderById` on `lib/services/api_service.dart` (depends on T002)
  - **Acceptance**: `OrderService().getCustomerOrderById(id)` calls `ApiEndpoints.customerOrderById(id)` and returns `ApiResponse` via `ApiClient.get`.
- [X] T025 [P] [US2] [Flutter] Create `OrderTimelineWidget` rendering completed, current, upcoming, and `Cancelled`/`Rejected` terminated steps (with timestamps when present and clean fallback when `null`) styled with `AppColors` in `lib/widgets/order_timeline_widget.dart` (depends on T010)
  - **Acceptance**: Widget accurately differentiates `Pending -> Confirmed -> Processing -> Shipped -> Delivered` happy path from `Cancelled` and `Rejected` terminal outcomes and wraps cleanly at `320px` width.
- [X] T026 [US2] [Flutter] Create `CustomerOrderDetailScreen` showing full item breakdown, delivery address, payment method/status, `OrderTimelineWidget`, `RefreshIndicator`, and 15-second `Timer.periodic` polling paused immediately via `WidgetsBindingObserver`, `ModalRoute.of(context)?.secondaryAnimation` route-push/pop listener, and explicit pause/resume around awaited modal dialogs/navigation, and stopped permanently on terminal status (`delivered`, `cancelled`, `rejected`) in `lib/screens/customer_order_detail_screen.dart` (depends on T024, T025)
  - **Acceptance**: Screen polls `getCustomerOrderById` every 15s only while visible and foregrounded for non-terminal orders, pauses immediately (cancelling active timer) on backgrounding, dialog open, or pushing another route without modifying `lib/main.dart`, resumes cleanly on return, and preserves previously loaded data if a poll fails.
- [X] T027 [US2] [Flutter] Connect order card tap in `lib/screens/customer_orders_screen.dart` and post-checkout `"Track Order"` shortcut in `lib/screens/main_shell_screen.dart` to open `CustomerOrderDetailScreen` for the selected/created order ID (depends on T016, T026)
  - **Acceptance**: Tapping an order card or post-checkout `"Track Order"` opens `CustomerOrderDetailScreen` (falling back to `CustomerOrdersScreen` if order ID is unavailable) and refreshes the parent `CustomerOrdersScreen` list upon returning if status changed.
- [X] T028 [P] [US2] [Flutter] Update `FarmerOrdersSheet` in `lib/widgets/farmer_orders_sheet.dart` to add `"Start Processing"` (`confirmed -> processing`), change `"Reject"` on `pending` orders to submit `'rejected'`, and render distinct badges for `processing`, `cancelled`, and `rejected`
  - **Acceptance**: Farmers advance orders through `Confirm Order -> Start Processing -> Mark Shipped -> Mark Delivered`, `"Reject"` sends `'rejected'`, and existing dashboard reload callbacks remain intact.

### Automated Tests (US2)

- [X] T029 [P] [US2] [Tests] Add backend automated tests in `backend/test_api.py` creating/checking out a Farmer #1-owned product (e.g., `productId=4`) for Farmer #1 happy-path 5-stage transitions (`Pending->Confirmed->Processing->Shipped->Delivered`) and `Reject -> rejected`, verifying `403` when Farmer #1 attempts to update Farmer #2's `productId=7` order, testing `GET /api/customer/orders/{id}` (`403` cross-customer denial), invalid jump rejections (`400`), and legacy order timeline fallback
  - **Acceptance**: `backend/.venv/Scripts/python backend/test_api.py` passes all Farmer #1 transitions, verifies `403` cross-farmer protection on Farmer #2's order, and validates timeline milestones and legacy order fallback.
- [X] T030 [P] [US2] [Tests] Add deterministic offline Flutter widget tests (using injected/mocked `OrderService` or `Dio` `HttpClientAdapter` with zero real network calls) for `OrderTimelineWidget` (5-stage, legacy `null` timestamps, `Cancelled`, `Rejected`), `CustomerOrderDetailScreen` 15s polling lifecycle (active poll tick, immediate pause on `AppLifecycleState.paused`, dialog/`secondaryAnimation` pause & resume, terminal stop), and `FarmerOrdersSheet` (`Start Processing`, `Reject -> rejected`) in `test/order_tracking_test.dart`
  - **Acceptance**: `flutter test` runs deterministically offline, verifies exact poll call counts across active/paused/resumed/terminal transitions, and verifies zero overflow across `320px`–`412px` widths.

**Checkpoint**: User Stories 1 and 2 are complete and verified end-to-end.

---

## Phase 5: User Story 3 - Role-Scoped Cancellation, UPI Refund Tracking & Order Filtering (Priority: P3)

**Goal**: Enforce customer `Pending`-only cancellation, farmer `Pending`-only reject/cancel, admin `Pending`/`Confirmed`/`Processing` cancellation with mandatory non-whitespace reason, strict `Shipped`/`Delivered` cutoff, independent `paid` UPI -> `refund_pending` -> provider-confirmed `refunded` flow (with `Payment` upsert), unpaid `COD` no-refund handling, and status filter chips in Order History.

**Independent Test**: Verify customer cancel works only on `Pending` (including empty request body), admin cancel requires non-whitespace reason across all routes and fails on `Shipped`/`Delivered`, cancelled `UPI` orders remain `refund_pending` until `POST /api/payments/refund/confirm` (even without a prior `Payment` row), `COD` orders never enter `refund_pending`, and filter chips narrow order lists accurately.

### Backend & API Tasks (US3)

- [X] T031 [P] [US3] [Backend] Implement `PaymentService.record_payment` (`'pending'` intent only), signed `apply_verified_capture_webhook` (`'pending'/'failed' -> 'paid'` with amount/currency/signature/uniqueness checks & `200` duplicate ACK), `mark_refund_pending(db, order)` (`'paid' -> 'refund_pending'`), `confirm_refund` (audit reference + `409` uniqueness returning `501` keeping `'refund_pending'`), and signed `apply_verified_provider_webhook` (`'refund_pending' -> 'refunded'` + `200` duplicate ACK preserving `paymentId` and setting `refundId`) in `backend/app/services/payment_service.py` per `data-model.md`
  - **Acceptance**: Both `COD` & `UPI` start `'pending'`; client `/record` cannot mark `'paid'`; only verified `/webhook/capture` marks `'paid'`; manual `confirm_refund` logs `refundId` returning `501` keeping `'refund_pending'`; only verified `/webhook/refund` marks `'refunded'`; exact duplicate webhook retries return `200` (`duplicate: true`) with zero duplicate records or notifications while conflicting IDs return `409`.
- [X] T032 [US3] [Backend] Implement server-side checkout pricing/stock validation (`Product.pricePerKg`, `isAvailable`, `quantity > 0`, `availableQuantity`, missing-product rejection without fake `farmerId=1`), legacy mixed-farmer farmer-order item filtering, `OrderService.cancel_order_by_customer` (`role=='customer'` + `Pending -> Cancelled` + `Order.customerId` check), `OrderService.cancel_order_by_admin` (`Pending|Confirmed|Processing -> Cancelled` requiring trimmed reason >= 3 chars), and `Shipped`/`Delivered` cutoff in `backend/app/services/order_service.py` per `data-model.md` (depends on T020, T031)
  - **Acceptance**: Checkout derives totals strictly from DB `Product.pricePerKg`; deleted cart items return `400`; `get_farmer_orders` excludes foreign items on legacy mixed-farmer rows; customer cancelling `Confirmed+` fails (`400`) and non-customer callers fail (`403`); cancelled captured `UPI` sets `paymentStatus='refund_pending'`; uncaptured `UPI` and unpaid `COD` keep `paymentStatus='pending'`.
- [X] T033 [US3] [API] Add `POST /api/customer/orders/{id}/cancel` enforcing `role == 'customer'` and accepting optional `data: Optional[CustomerCancelRequest] = Body(default=None)` in `backend/app/routers/customers.py` per `contracts/order-tracking-api.yaml` (depends on T032)
  - **Acceptance**: Returns `200 OK` with updated `CustomerOrderDetail` (`status='cancelled'`) for customer's own `Pending` order even when request body is omitted or `{}` (no `422`), `403` for non-customer roles or other customers' orders, and `400` if `Confirmed` or later.
- [X] T034 [P] [US3] [API] Add `POST /api/admin/orders/{id}/cancel` (`require_admin`, mandatory trimmed reason) and enrich `GET /api/admin/orders` with `items`, `paymentStatus`, `cancellationReason`, and customer/farmer details in `backend/app/routers/admin.py` per `contracts/order-tracking-api.yaml` (depends on T032)
  - **Acceptance**: Admin can cancel `Pending`/`Confirmed`/`Processing` with valid non-whitespace reason (`422` if blank/whitespace, `400` if `Shipped`/`Delivered`, `403` for non-admin), and `GET /api/admin/orders` returns real enriched platform orders for `FarmerOrdersSheet` admin mode.
- [X] T035 [P] [US3] [API] Add HMAC-SHA256 verified `POST /api/payments/webhook/capture` and `POST /api/payments/webhook/refund` (idempotent `200` `duplicate: true` on exact retry; `409` on conflict; `401` on invalid signature; `501` when secret unconfigured) alongside `POST /api/payments/refund/confirm` (`require_admin`, uniqueness + audit log returning `501` keeping `refund_pending`) in `backend/app/routers/payments.py` per `contracts/order-tracking-api.yaml` (depends on T031)
  - **Acceptance**: Manual `POST /api/payments/refund/confirm` logs audit trail and returns `501` keeping `Order.paymentStatus == 'refund_pending'`; conflicting refund/payment IDs fail (`409`); signed capture & refund webhooks validate signature/amount/currency/state and acknowledge exact duplicate retries with `200`.

### Flutter Frontend Tasks (US3)

- [X] T036 [P] [US3] [Flutter] Add `cancelCustomerOrder(int orderId, {String? reason})` in `lib/services/order_service.dart`, add `cancelAdminOrder(int orderId, String reason)` and `confirmOrderRefund(int orderId, String providerRefundId, {String? note})` in `lib/services/admin_service.dart`, and expose them on `lib/services/api_service.dart` (depends on T002)
  - **Acceptance**: Service methods delegate cleanly through `ApiClient.post` and preserve existing `ApiException` error propagation.
- [X] T037 [US3] [Flutter] Add status filter chips (`All`, `Active`, `Delivered`, `Cancelled / Rejected`) to `lib/screens/customer_orders_screen.dart` (depends on T014)
  - **Acceptance**: Switching chips accurately filters displayed orders without losing loaded list state and wraps cleanly on narrow screens.
- [X] T038 [US3] [Flutter] Add `"Cancel Order"` button + confirmation prompt strictly when `order.canCustomerCancel` (`status == 'pending'`), hide it for `Confirmed+`, and render distinct `Refund Pending` / `Refunded` / `No Refund Needed (COD)` payment banners in `lib/screens/customer_order_detail_screen.dart` (depends on T026, T036)
  - **Acceptance**: Cancelling a `Pending` paid UPI order displays `Cancelled` + `Refund Pending` (never `"Refunded"`), cancelling a `Pending` COD order displays `Cancelled` + `"Payment not collected • No refund needed"`, and `Confirmed`+ orders never render a cancel button.
- [X] T039 [US3] [Flutter] Update `FarmerOrdersSheet` in `lib/widgets/farmer_orders_sheet.dart` to load `ApiService().getAllOrders()` when opened by an `admin` (preserving `ApiService().getFarmerOrders()` for `farmer`) and add the admin cancel-with-mandatory-reason dialog (trimmed length >= 3) on `Pending`/`Confirmed`/`Processing` orders (hidden on `Shipped`/`Delivered`) (depends on T028, T034, T036)
  - **Acceptance**: Admin opening `Order Logistics & Hubs` sees real platform orders via `/api/admin/orders` and can cancel `Pending`/`Confirmed`/`Processing` with a trimmed non-empty reason (cannot cancel `Shipped`/`Delivered`); farmer mode still loads `getFarmerOrders()` and retains `Reject -> rejected` on `Pending` only.

### Automated Tests (US3)

- [X] T040 [P] [US3] [Tests] Add backend automated tests in `backend/test_api.py` (strictly against isolated `agrismart_test`) covering server-side checkout pricing/stock/deleted-product checks, legacy unique indexes & duplicate-stop guard, legacy mixed-farmer item isolation, strict `admin`/`customer` `403` across all farmer endpoints, customer `Pending`-only cancel (`role == 'customer'`), admin mandatory trimmed reason & `Shipped`/`Delivered` cutoff, Admin GMV exclusion, pending `COD`/`UPI` startup, idempotent & concurrent `200` duplicate capture/refund webhooks vs `409` conflicts, `501` refund audit log, and `COD` / uncaptured `UPI` no-refund
  - **Acceptance**: `backend/.venv/Scripts/python backend/test_api.py` validates every role rule, server pricing check, webhook idempotency/conflict path, unique-index migration, and error status code strictly against `agrismart_test` (never `agrisokat`).
- [X] T041 [P] [US3] [Tests] Add deterministic offline Flutter widget tests for filter chips, `Pending`-only cancel button visibility, `Refund Pending` vs `COD` no-refund labels, and `FarmerOrdersSheet` admin mode (`getAllOrders()` + mandatory trimmed reason dialog) vs farmer mode (`getFarmerOrders()`) in `test/order_tracking_test.dart`
  - **Acceptance**: `flutter test` verifies all UI states, role-specific sheet loading, and responsive bounds cleanly offline.

**Checkpoint**: All three user stories and every business rule are complete and independently verified.

---

## Phase 6: Polish, Documentation & End-to-End Verification

**Purpose**: Synchronize project documentation and verify the entire feature end-to-end across backend and Flutter.

- [X] T042 [P] [Docs] Update `backend/README.md` documenting customer order history, live tracking, role-scoped cancellation, and refund confirmation endpoints
  - **Acceptance**: Endpoint table in `backend/README.md` matches `contracts/order-tracking-api.yaml` and implemented routers accurately.
- [X] T043 [P] [Docs] Update `README.md` documenting Customer Order History, Live 15s Tracking, and updated Farmer/Admin order lifecycle flows
  - **Acceptance**: Screen overview and project structure in `README.md` match implemented Flutter screens/widgets accurately.
- [ ] T044 [Verification] Execute final full regression pass (`backend/.venv/Scripts/python backend/test_api.py` on isolated `agrismart_test`, `flutter analyze --no-pub`, `flutter test --no-pub`), confirm `SC-001` `< 2.0s` order-history latency, and verify every walkthrough in `specs/001-customer-order-tracking/quickstart.md` (depends on T001–T043)
  - **Acceptance**: Automated suites pass against `agrismart_test` (never `agrisokat`) and offline Flutter widget tests (`320px`–`412px`); left unchecked while `quickstart.md` Section 4 interactive two-device physical walkthrough has not been executed manually.

---

## Dependencies & Execution Order

```text
Phase 1 (Setup: T001-T002)
  -> Phase 2 (Foundational DB/Schemas/Models: T003-T010)
       -> Phase 3 (US1: Order History List + Orders Tab + Checkout Shortcut: T011-T018) [MVP]
            -> Phase 4 (US2: Live 15s Timeline + Farmer Start Processing: T019-T030)
                 -> Phase 5 (US3: Role Cancels + UPI Refund Confirmation + Filters: T031-T041)
                      -> Phase 6 (Docs & Full Regression Verification: T042-T044)
```

- **Database -> Backend -> API -> Flutter -> Tests**: Within each phase, database migrations/models precede service business logic, services precede API routers, API contracts precede Flutter screens/sheets, and automated backend + Flutter tests verify each completed increment.
- **Suggested MVP Scope**: Phases 1–3 (`T001`–`T018`) deliver a complete, secure, independently testable Customer Order History list wired strictly to the customer `Orders` tab and post-checkout shortcut.
