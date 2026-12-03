# Feature Specification: Customer Order History and Live Order Tracking

**Feature Branch**: `001-customer-order-tracking`

**Created**: 2026-12-02

**Status**: Ready for Planning

**Input**: User description: "Customer Order History and Live Order Tracking feature in existing AgriSmart application: allow customers to view all their previous orders; display order ID, products, quantity, price and order date; show order status (Pending, Confirmed, Processing, Shipped, Delivered); provide a detailed order tracking timeline; integrate with existing mobile client and backend while reusing existing data models, endpoints, and architecture without rebuilding or replacing existing functionality."

## Clarifications

### Session 2026-12-02

- **Q1 (Live Tracking Refresh)**: Automatic polling every 15 seconds for active (non-terminal) orders while the tracking screen is visible, plus manual pull-to-refresh. Polling MUST pause when the tracking screen is inactive/not visible or when the app moves to the background, and resume when visible/foregrounded again.
- **Q2 (`Processing` Stage, Terminal Outcomes & Transition Rules)**: Add a `Start Processing` action to the farmer workflow so fulfillment progresses through `Pending -> Confirmed -> Processing -> Shipped -> Delivered`. Handle `Cancelled` and `Rejected` as separate terminal outcomes displayed clearly in the customer order timeline. Enforce valid status transitions in the backend.
- **Q3 (Navigation Entry & Customer Cancellation)**: Wire the existing customer bottom navigation `Orders` tab to open Customer Order History, and add a shortcut after successful checkout. Allow customers to cancel only `Pending` orders; once an order is `Confirmed` or beyond, customers cannot cancel it directly.
- **Business Rules (Final Confirmations)**:
  - Farmer `Reject` MUST transition `Pending` orders to `Rejected`; `Cancelled` is reserved for customer and authorized cancellations.
  - Role-scoped authorization and cancellation matrix enforced in backend: customers (`role == 'customer'` and `order.customerId == actor.id`) may cancel only `Pending` orders; farmers (`role == 'farmer'` and non-null `order.farmerId == actor.id`) strictly own `/api/farmer/*` routes (admins receive `403` on farmer endpoints) and may advance `Pending -> Confirmed -> Processing -> Shipped -> Delivered` or reject/cancel only `Pending` orders; admins (`role == 'admin'`) use dedicated admin routes (`/api/admin/orders/{id}/cancel`) to cancel `Pending`, `Confirmed`, or `Processing` orders only with a mandatory non-empty cancellation reason (`>= 3` trimmed chars); no role may cancel orders at or after `Shipped` or `Delivered`.
  - Keep order status and payment status separate. **Both `COD` and `UPI` orders start at checkout with `paymentStatus = 'pending'`**; client payment calls never mark an order `'paid'`. Only a cryptographically verified payment-provider capture webhook (`POST /api/payments/webhook/capture` validating signature, amount, currency, order state, and uniqueness) may transition `paymentStatus` to `'paid'`. Paid orders cancelled or rejected transition payment status to `refund_pending` and MUST transition to `refunded` only after verified payment-provider refund confirmation (`POST /api/payments/webhook/refund`); uncaptured (`pending`) UPI orders and unpaid COD orders require no refund and stay `pending`. Exact duplicate webhook retries are safely acknowledged (`HTTP 200`, `duplicate: true`) with zero duplicate `Payment` or `Notification` records.
  - Checkout MUST compute unit prices, subtotals, and totals strictly from server-side database product records (`Product.pricePerKg`), reject missing/deleted, unavailable, non-positive, or out-of-stock quantities across both direct and cart checkouts, reject mixed-farmer carts, and filter farmer order items strictly by the authenticated farmer's product ownership even on legacy mixed-farmer rows.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - View Customer Order History List (Priority: P1)

An authenticated customer taps the `Orders` tab in the customer bottom navigation bar (or opens the post-checkout shortcut) to view a chronological list of all orders they have placed, ordered from newest to oldest. Each order card clearly displays the order ID (`orderNumber`), order date, ordered products with quantities and unit/line pricing, total order amount, separate payment status indicator, and a color-coded order status badge (`Pending`, `Confirmed`, `Processing`, `Shipped`, `Delivered`, `Cancelled`, or `Rejected`).

**Why this priority**: Viewing complete purchase history with item-level details and current status is the core entry point for order transparency; every subsequent tracking and cancellation interaction depends on it.

**Independent Test**: Sign in as a customer with both historical and newly placed orders, open the `Orders` tab, and verify every order owned by that customer renders with accurate order ID, product names, quantities, prices, total amount, order date, separate payment status, and current order status badge, while orders belonging to other customers are never returned or displayed.

**Acceptance Scenarios**:

1. **Given** an authenticated customer with multiple placed orders, **When** they tap the `Orders` tab in bottom navigation, **Then** all their orders appear sorted newest-first, each showing order ID, order date, ordered products with quantities and prices, total amount, payment status, and current order status badge.
2. **Given** an authenticated customer who completes checkout from the cart, **When** the order confirmation appears and they select the shortcut to view/track orders, **Then** they navigate directly to their orders with the newly placed order shown at the top in `Pending` status.
3. **Given** an authenticated customer with no prior orders, **When** they open the `Orders` tab, **Then** a helpful empty state appears inviting them to browse marketplace produce without errors.
4. **Given** two different customers (Customer A and Customer B), **When** Customer A loads order history, **Then** only Customer A's orders are returned and shown; Customer B's orders are strictly excluded.

---

### User Story 2 - Live Order Tracking Timeline & Farmer Processing Flow (Priority: P2)

A customer selects any order from Order History (or navigates via the post-checkout shortcut) to open its detailed Order Tracking view. The detail view shows full item breakdown (every product, quantity, price, and subtotal), delivery address, payment method and independent payment status (`pending`, `paid`, `refund_pending`, `refunded`), order date, total amount, cancellation reason if present, and a detailed visual tracking timeline. Active orders follow the five-stage fulfillment sequence (`Pending -> Confirmed -> Processing -> Shipped -> Delivered`), showing completed milestones with recorded transition timestamps, highlighting the current active stage, and displaying upcoming stages as pending. `Cancelled` and `Rejected` orders render distinct terminal outcomes in the timeline. While the tracking view is visible for an active order, status updates made by the farmer (`Confirm Order` -> `Start Processing` -> `Mark Shipped` -> `Mark Delivered`, or `Reject` on `Pending`) appear automatically within 15 seconds or immediately via pull-to-refresh.

**Why this priority**: Providing a stage-by-stage timeline backed by farmer `Processing` support and lifecycle-aware 15-second live polling delivers real-time post-purchase visibility without heavy infrastructure changes.

**Independent Test**: Open an active order's tracking view as a customer, advance its status through `Confirmed`, `Processing`, `Shipped`, and `Delivered` from the farmer order workflow, and verify the customer timeline updates automatically within 15 seconds while the screen is visible, stops polling when backgrounded or navigated away, and displays recorded timestamps per stage.

**Acceptance Scenarios**:

1. **Given** an order in `Processing` status, **When** the customer opens its tracking detail view, **Then** `Pending`, `Confirmed`, and `Processing` are shown as completed/active milestones with their recorded timestamps, while `Shipped` and `Delivered` remain upcoming.
2. **Given** a farmer viewing a `Confirmed` order in farmer order management, **When** the farmer selects `Start Processing`, **Then** the order transitions to `Processing`, records the transition timestamp, and notifies the customer.
3. **Given** a farmer viewing a `Pending` order in farmer order management, **When** the farmer selects `Reject`, **Then** the order transitions to `Rejected` (distinct from `Cancelled`), updates `paymentStatus` to `refund_pending` if already paid (or leaves unpaid COD unrefunded), and displays the `Rejected` terminal outcome in the customer timeline.
4. **Given** a customer actively viewing a `Pending` order's tracking timeline, **When** the farmer advances the order while the tracking view stays visible in the foreground, **Then** the tracking screen automatically polls within 15 seconds and updates the timeline without manual reload.
5. **Given** the customer is on the tracking screen for an active order and switches to another app (background) or navigates to another tab/screen, **When** the screen becomes inactive, **Then** automatic polling pauses immediately and resumes only when the tracking view becomes visible and active again.
6. **Given** an order reaches a terminal state (`Delivered`, `Cancelled`, or `Rejected`), **When** viewing its tracking timeline, **Then** automatic polling stops and the timeline displays the terminal outcome (`Delivered` completed, or distinct `Cancelled` / `Rejected` state).
7. **Given** an existing legacy order created before per-stage tracking events were recorded, **When** the customer opens its timeline, **Then** completed prior stages display cleanly without errors or fabricated timestamps.

---

### User Story 3 - Role-Scoped Cancellation, Refund Tracking & Order Filtering (Priority: P3)

While browsing Order History or viewing a `Pending` order's details, a customer can cancel their own `Pending` order directly (with confirmation). Once an order is `Confirmed` or in any later stage, direct customer cancellation is disabled in the UI and rejected by backend rules. Farmers may reject or cancel only `Pending` orders. Platform admins may cancel `Pending`, `Confirmed`, or `Processing` orders with a mandatory cancellation reason, and no role may cancel orders once `Shipped` or `Delivered`. When a paid order (such as a paid UPI order) is cancelled or rejected, its payment status moves to `refund_pending` until verified payment provider confirmation marks it `refunded`; unpaid COD orders never enter `refund_pending`. Customers can also filter Order History by status and pull to refresh at any time.

**Why this priority**: Enforcing strict role-scoped cancellation rules and honest payment-versus-order status separation prevents fulfillment conflicts and prevents falsely reporting refunds before payment provider confirmation.

**Independent Test**: Verify customer and farmer cancellations succeed only on `Pending` orders, admin cancellations succeed on `Pending`/`Confirmed`/`Processing` only with a non-empty reason, all cancellations fail once `Shipped` or `Delivered`, paid UPI cancellations transition payment status to `refund_pending` (not `refunded`) until provider confirmation, and COD cancellations require no refund.

**Acceptance Scenarios**:

1. **Given** a customer viewing their own paid UPI order in `Pending` status, **When** they cancel the order and confirm the prompt, **Then** order status transitions to `Cancelled`, `paymentStatus` transitions independently to `refund_pending` (not `refunded`), the timeline displays both the `Cancelled` order state and `Refund Pending` payment state, and the farmer is notified.
2. **Given** a customer viewing their own unpaid COD order in `Pending` status, **When** they cancel the order, **Then** order status transitions to `Cancelled`, no refund is initiated or marked `refund_pending`, and the UI indicates payment was not collected / no refund required.
3. **Given** an order in `Confirmed`, `Processing`, `Shipped`, or `Delivered` status, **When** the customer attempts to cancel via UI or direct backend request, **Then** the UI offers no cancel action and the backend rejects the request with an authorization/state-transition error.
4. **Given** an admin cancelling a `Confirmed` or `Processing` order, **When** a valid non-empty cancellation reason is supplied, **Then** the order transitions to `Cancelled`, records the reason in the order and timeline, and transitions any collected payment to `refund_pending`; if the reason is blank or the order is `Shipped`/`Delivered`, the backend rejects the request.
5. **Given** an order in `refund_pending` payment status, **When** verified payment provider confirmation is received, **Then** `paymentStatus` transitions to `refunded`; without provider confirmation, `paymentStatus` remains `refund_pending`.
6. **Given** a customer with orders across multiple statuses, **When** they select a status filter in Order History, **Then** only matching orders are displayed until reset to `All`.

---

### Edge Cases

- What happens when an order contains multiple products? All ordered items (product name, quantity, unit price, and subtotal) must appear clearly in the detail view and be summarized cleanly in the history card.
- What happens when a farmer, customer, or admin attempts an invalid status transition (e.g., `Pending -> Shipped`, `Confirmed -> Cancelled` by customer or farmer, `Shipped -> Cancelled` by admin, `Delivered -> Pending`, or modifying a `Cancelled`/`Rejected` order)? The backend must reject the transition with a clear error message and leave the stored status unchanged.
- What happens if an admin submits a cancellation request for a `Confirmed` order with an empty or whitespace-only cancellation reason? The backend must reject the request and keep the order status unchanged.
- What happens if a customer tries to cancel an order at the exact moment the farmer confirms it? The backend checks the authoritative persisted order status; because the order is now `Confirmed`, the cancellation is rejected and the client refreshes to display `Confirmed`.
- What happens if a customer attempts to view or cancel an order ID that does not exist or belongs to another customer, or a farmer tries to update an order assigned to a different farmer? The backend denies access without exposing unauthorized order details.
- What happens when a paid order is cancelled or rejected before payment provider refund settlement completes? The system MUST display `Refund Pending` (never `Refunded` / `Refund Successful`) until actual provider confirmation arrives.
- What happens when a product in a historical order has later been edited or deleted from the catalog? The order history and detail view continue showing the snapshot product name, quantity, and price captured at checkout time.
- What happens during a temporary network outage while polling or pulling to refresh? Previously loaded order data remains visible on screen with a recoverable error notice and retry option.
- What happens on narrow mobile viewports (320px width) with long product names, multi-item orders, cancellation reasons, or long addresses? Cards and timeline rows wrap cleanly without horizontal overflow.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST allow authenticated customers to view their complete order history sorted newest-first via the customer bottom navigation `Orders` tab.
- **FR-002**: System MUST provide a direct navigation shortcut from the post-checkout confirmation dialog so customers can jump immediately to their order history or newly created order tracking view.
- **FR-003**: System MUST enforce strict role and ownership checks on backend order retrieval, checkout, product operations, and status transitions: customer order reads/cancellations enforce `order.customerId == current_user.id` and `role == 'customer'` on cancellation; farmer dashboard, sales history, product management, and order fulfillment routes strictly require `role == 'farmer'` (admins do not automatically inherit farmer endpoints) and `order.farmerId == current_user.id` with non-null `farmerId`; farmer order reads MUST return only items whose associated `Product` belongs to that farmer (preventing legacy mixed-farmer item leaks); admin analytics/GMV and farmer revenue MUST exclude `cancelled` and `rejected` orders.
- **FR-004**: Each order summary in Customer Order History MUST display the order ID (`orderNumber`), order date, ordered products (names, quantities, prices), total amount, current order status badge, and independent payment status indicator.
- **FR-005**: The Order Tracking detail view MUST display full item-by-item details (product name, quantity, unit price, subtotal), delivery address, payment method, independent payment status, order date, total amount, cancellation reason (when applicable), and a step-by-step tracking timeline.
- **FR-006**: System MUST keep order status (`Pending`, `Confirmed`, `Processing`, `Shipped`, `Delivered`, `Cancelled`, `Rejected`) and payment status (`pending`, `paid`, `refund_pending`, `refunded`, `failed`) completely separate across data storage, backend validation, and mobile UI presentation.
- **FR-007**: Farmer order management MUST include a `Start Processing` action on `Confirmed` orders so farmers advance orders sequentially through `Pending -> Confirmed -> Processing -> Shipped -> Delivered`, and MUST update the farmer `Reject` action on `Pending` orders to transition status to `Rejected` (`rejected`) while reserving `Cancelled` (`cancelled`) for cancellations.
- **FR-008**: Backend MUST strictly enforce role-based order status transition rules:
  - Happy path progression (`farmer` owner only): `Pending -> Confirmed -> Processing -> Shipped -> Delivered` (no skipped stages or backward transitions).
  - Customer cancellation (`customer` owner only): `Pending -> Cancelled` only (strictly forbidden for `Confirmed`, `Processing`, `Shipped`, `Delivered`, `Cancelled`, or `Rejected`, and forbidden for non-`customer` callers via the customer cancellation route).
  - Farmer rejection or cancellation (`farmer` owner only): `Pending -> Rejected` or `Pending -> Cancelled` only (strictly forbidden once `Confirmed` or later).
  - Admin cancellation (`admin` via dedicated admin route only): `Pending`, `Confirmed`, or `Processing` -> `Cancelled` ONLY when a non-whitespace cancellation reason (`>= 3` chars) is provided.
  - Absolute cutoff: No role (`customer`, `farmer`, or `admin`) may cancel or reject an order once it reaches `Shipped` or `Delivered`, and no transitions are allowed out of terminal states (`Delivered`, `Cancelled`, `Rejected`).
- **FR-009**: Both `COD` and `UPI` orders MUST initialize at checkout with `paymentStatus = 'pending'`. Client endpoints (`POST /api/payments/record`) MUST NOT mark an order `'paid'`; only a cryptographically verified payment-provider capture webhook (`POST /api/payments/webhook/capture` validating signature, amount, `'INR'` currency, non-terminal order state, and unique payment ID) may mark `paymentStatus = 'paid'`. On cancellation or rejection of an order whose `paymentStatus` is `paid`, backend MUST transition `paymentStatus` to `refund_pending` and MUST NOT mark it `refunded` from manual admin input (`POST /api/payments/refund/confirm` logs audit reference returning `501` while keeping `refund_pending`). Transition from `refund_pending` to `refunded` MUST occur only upon verified provider refund webhook (`POST /api/payments/webhook/refund`). Cancelling an uncaptured (`pending`) UPI order or unpaid COD order MUST keep `paymentStatus = 'pending'` without entering `refund_pending`. Exact duplicate capture or refund webhook retries for the same order and matching provider reference ID MUST return `HTTP 200` (`duplicate: true`) idempotently without creating duplicate records or notifications, while conflicting IDs or cross-order reuse return `HTTP 409`.
- **FR-009a**: Checkout (both cart and direct-item) MUST resolve unit prices, subtotals, totals, and farm ownership strictly from trusted database `Product` records (`pricePerKg`, `isAvailable`, `availableQuantity`, `farmerId`), reject client-submitted price overrides, reject non-positive or out-of-stock quantities, and reject deleted/missing cart products explicitly rather than assigning a fallback `farmerId`.
- **FR-010**: Backend MUST record chronological status-history events (status, optional actor/note/reason context, and exact transition timestamp) whenever an order is created or changes status, and gracefully render legacy orders lacking granular transition events without fabricating timestamps.
- **FR-011**: While the customer tracking detail view is visible and active for a non-terminal order (`Pending`, `Confirmed`, `Processing`, `Shipped`), the mobile client MUST automatically poll for updates every 15 seconds and support manual pull-to-refresh on both Order History and Order Tracking views.
- **FR-012**: Automatic polling MUST pause immediately when the tracking view is inactive/off-screen or when the application enters the background, resume when visible and foregrounded again, and stop permanently once the order reaches `Delivered`, `Cancelled`, or `Rejected`.
- **FR-013**: Customers MUST be presented a confirmation prompt before cancelling a `Pending` order; once an order is `Confirmed` or beyond, the cancel action MUST be hidden/disabled in the UI in addition to backend enforcement.
- **FR-014**: Customer Order History MUST allow filtering orders by status group (e.g., `All`, `Active`, `Delivered`, `Cancelled / Rejected`).
- **FR-015**: System MUST reuse existing order, order-item, payment, notification, authentication, and service architecture wherever possible, extending database schema and API contracts minimally without breaking existing checkout, marketplace, payment, or farmer workflows.
- **FR-016**: Failed network refreshes or action requests MUST preserve already-loaded order data on screen and surface a clear, recoverable error message with retry capability.

### Key Entities *(include if feature involves data)*

- **Order**: Existing purchase record holding unique `orderNumber`, customer reference, farmer reference, total amount, current fulfillment `status`, independent `paymentStatus`, `paymentMethod`, `deliveryAddress`, optional `cancellationReason`, `createdAt`, `updatedAt`, and associated `OrderItem` records.
- **OrderItem**: Existing line-item purchase snapshot storing `orderId`, `productId`, `productName`, `quantity`, `unitPrice`, and `subtotal`.
- **OrderStatusEvent (Tracking Milestone)**: Chronological status transition record linked to an `Order`, storing `status`, optional actor role/note/reason, and exact transition timestamp (`createdAt`) to power the tracking timeline without overwriting prior milestones.
- **Payment**: Existing payment record linked to an `Order`, tracking payment method, amount, provider/transaction references, and independent payment/refund lifecycle (`pending`, `completed`/`paid`, `refund_pending`, `refunded`, `failed`) updated to `refunded` only after verified provider confirmation.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Customers can open the `Orders` tab or tap the post-checkout shortcut and view all of their orders (with order ID, products, quantities, prices, order date, order status, and payment status) in under 2 seconds under normal network conditions.
- **SC-002**: 100% of orders belonging to the signed-in customer appear with accurate item breakdowns and totals, and 0% of orders belonging to other customers are viewable or modifiable.
- **SC-003**: When a farmer transitions an active order through `Confirmed -> Processing -> Shipped -> Delivered` (or `Pending -> Rejected`), a customer keeping the tracking view visible observes the updated stage and timestamp within 15 seconds automatically (or immediately on pull-to-refresh).
- **SC-004**: 0 background polling requests are issued while the tracking screen is closed, inactive, or the mobile app is backgrounded, or after an order enters `Delivered`, `Cancelled`, or `Rejected`.
- **SC-005**: 100% of unauthorized or invalid state transitions—including customer/farmer cancellations on non-`Pending` orders, admin cancellations missing a reason, and any cancellation after `Shipped` or `Delivered`—are rejected by backend validation without mutating stored state.
- **SC-006**: 100% of cancelled or rejected paid UPI orders enter `refund_pending` (0% prematurely marked `refunded` without provider confirmation), and 0% of unpaid COD cancellations enter `refund_pending`.
- **SC-007**: Existing customer checkout, marketplace browsing, payment recording, farmer order management, and automated test suites pass with zero regressions, and all new/updated views render cleanly without overflow across 320px–412px mobile viewports.

## Assumptions & Integration Constraints

- Existing `Order`, `OrderItem`, `Payment`, `Notification`, and backend/mobile service layers will be reused and minimally extended (adding status transition history persistence, optional cancellation reason storage, `refund_pending` support in payment status, enriched order payloads with line items and timeline milestones, and customer/admin/provider-refund endpoints where missing).
- Both `COD` and `UPI` orders start in `paymentStatus = 'pending'`; verified payment-provider capture and refund settlement webhooks (`POST /api/payments/webhook/capture` and `POST /api/payments/webhook/refund` authenticated via `PAYMENT_GATEWAY_WEBHOOK_SECRET` + `X-Provider-Signature`) are modeled explicitly with idempotent duplicate acknowledgment (`200`, `duplicate: true`) and conflict guards (`409`).
- Existing `Order` rows that predate status-event logging will infer timeline presentation cleanly from `createdAt`, `updatedAt`, and current `status` without altering historical records.
- Order tracking covers fulfillment stage milestones, timestamps, and payment/refund clarity, not real-time GPS courier map coordinates.
