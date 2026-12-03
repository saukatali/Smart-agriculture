# Data Model: Customer Order History and Live Order Tracking

**Feature**: `001-customer-order-tracking` | **Date**: 2026-12-02

## 1. Entity Overview & Relationships

```text
User (customer) 1 ──── * Order * ──── 1 User (farmer, nullable)
                           │
                           ├── 1..* OrderItem (snapshot items at checkout)
                           ├── 0..* OrderStatusEvent (chronological tracking milestones)
                           └── 0..* Payment (payment / refund records)
```

---

## 2. Database Entities

### 2.1 `Order` (`orders` table — Existing, Minimally Extended)

| Field | Type | Constraints | Notes / Changes |
|---|---|---|---|
| `id` | `Integer` | PK, auto-increment | Existing |
| `orderNumber` | `String(100)` | Unique, not null, indexed | Existing customer-facing order ID (`ORD-...`) |
| `customerId` | `Integer` | FK -> `users.id` (`CASCADE`), not null, indexed | Existing |
| `farmerId` | `Integer` | Nullable, indexed | Existing |
| `totalAmount` | `Float` | Not null, default `0.0` | Existing |
| `status` | `String(50)` | Not null, default `'pending'`, indexed | Allowed: `pending`, `confirmed`, `processing`, `shipped`, `delivered`, `cancelled`, `rejected` |
| `deliveryAddress` | `Text` | Nullable | Existing |
| `paymentMethod` | `String(100)` | Nullable, default `'COD'` | Existing (`COD`, `UPI`, etc.) |
| `paymentStatus` | `String(50)` | Not null, default `'pending'` | Allowed: `pending`, `paid`, `refund_pending`, `refunded`, `failed` |
| `itemsJson` | `Text` | Nullable | **FIX**: Map properly via `Column(Text, nullable=True)` (existing `order.py` omitted `Column(...)`) for legacy/seeded compatibility |
| `cancellationReason` | `Text` | Nullable | **NEW**: Mandatory when admin cancels (`pending`/`confirmed`/`processing`, stripped length >= 3); optional for customer/farmer |
| `customerName` | `String(255)` | Nullable | Existing |
| `customerMobile` | `String(50)` | Nullable | Existing |
| `refundActorUserId` | `Integer` | Nullable | Admin user ID who logged manual refund reference |
| `refundNote` | `Text` | Nullable | Audit/settlement note |
| `refundConfirmedAt` | `DateTime` | Nullable | Timestamp when verified refund webhook settled `'refunded'` |
| `createdAt` | `DateTime` | Server default `CURRENT_TIMESTAMP`, not null | Existing |
| `updatedAt` | `DateTime` | Server default + onupdate `CURRENT_TIMESTAMP`, not null | Existing |

**Relationships**:
- `items`: `1:N` `OrderItem` (`cascade="all, delete-orphan"`)
- `status_events`: **NEW** `1:N` `OrderStatusEvent` (`order_by="OrderStatusEvent.id.asc()"`, `cascade="all, delete-orphan"`)

---

### 2.2 `OrderItem` (`order_items` table — Existing, Reused)

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `Integer` | PK, auto-increment | Existing |
| `orderId` | `Integer` | FK -> `orders.id` (`CASCADE`), not null, indexed | Existing |
| `productId` | `Integer` | Nullable | Existing |
| `productName` | `String(255)` | Not null | Existing snapshot name |
| `quantity` | `Float` | Not null, default `1.0` | Existing |
| `unitPrice` | `Float` | Not null, default `0.0` | Existing unit price at purchase time (`schema.sql` aligned to `unitPrice`) |
| `subtotal` | `Float` | Not null, default `0.0` | Existing (`quantity * unitPrice`; `schema.sql` aligned to `subtotal`) |
| `refundActorUserId` | `Integer` | Nullable | Admin user ID who logged manual refund reference |
| `refundNote` | `Text` | Nullable | Audit/settlement note |
| `refundConfirmedAt` | `DateTime` | Nullable | Timestamp when verified refund webhook settled `'refunded'` |
| `createdAt` | `DateTime` | Server default `CURRENT_TIMESTAMP`, not null | Existing |
| `updatedAt` | `DateTime` | Server default + onupdate `CURRENT_TIMESTAMP`, not null | Existing |

*Note*: Serialized order payloads enrich each `OrderItem` with optional `unit` and `primaryImage` looked up safely from `Product` when the product still exists (defaulting cleanly to `"kg"` / `"grain"` if deleted). If a legacy/seeded `Order` has zero rows in `order_items`, `OrderService` safely falls back to parsing `Order.itemsJson`.

---

### 2.3 `OrderStatusEvent` (`order_status_events` table — New)

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `Integer` | PK, auto-increment | Chronological ordering key |
| `orderId` | `Integer` | FK -> `orders.id` (`CASCADE`), not null, indexed | Links milestone to `Order` |
| `status` | `String(50)` | Not null, indexed | Recorded status (`pending`, `confirmed`, `processing`, `shipped`, `delivered`, `cancelled`, `rejected`) |
| `actorUserId` | `Integer` | Nullable | User ID who triggered the transition |
| `actorRole` | `String(50)` | Nullable | Role of actor (`customer`, `farmer`, `admin`, `system`) |
| `note` | `Text` | Nullable | Human-readable milestone note or cancellation/rejection reason |
| `createdAt` | `DateTime` | Server default `CURRENT_TIMESTAMP`, not null | Exact milestone timestamp |

---

### 2.4 `Payment` (`payments` table — Existing, Reused)

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `Integer` | PK, auto-increment | Existing |
| `orderId` | `Integer` | Not null, indexed | Existing |
| `paymentId` | `String(255)` | Unique, nullable, indexed | Provider capture payment transaction ID (`pay_...`) set only on verified capture |
| `refundId` | `String(255)` | Unique, nullable, indexed | Provider refund reference ID (`rfnd_...`), preserved separately from `paymentId` |
| `amount` | `Float` | Not null | Existing |
| `currency` | `String(10)` | Default `'INR'` | Existing |
| `status` | `String(50)` | Not null, default `'pending'` | Extended values: `pending`, `completed`/`paid`, `refund_pending`, `refunded`, `failed` |
| `method` | `String(50)` | Default `'COD'` | Existing |
| `razorpayOrderId` | `String(255)` | Nullable | Existing |
| `signature` | `String(255)` | Nullable | Existing |
| `refundActorUserId` | `Integer` | Nullable | Admin user ID who logged manual refund reference |
| `refundNote` | `Text` | Nullable | Audit/settlement note |
| `refundConfirmedAt` | `DateTime` | Nullable | Timestamp when verified refund webhook settled `'refunded'` |
| `createdAt` | `DateTime` | Server default `CURRENT_TIMESTAMP`, not null | Existing |
| `updatedAt` | `DateTime` | Server default + onupdate `CURRENT_TIMESTAMP`, not null | Existing |

---

## 3. State Machines & Validation Rules

### 3.1 Order Fulfillment State Transitions (Enforced in Backend `OrderService`)

All status transitions—whether called via `PUT /api/farmer/orders/{id}/status`, `PUT /api/orders/{id}/status`, `POST /api/customer/orders/{id}/cancel`, or `POST /api/admin/orders/{id}/cancel`—MUST flow through `OrderService` role/state validation:

```text
             ┌──(customer cancel)────────────────────────► [cancelled] (terminal)
             │
             ├──(farmer cancel / reject)─────────────────► [rejected] or [cancelled] (terminal)
             │
[pending] ───┼──(farmer / admin)──► [confirmed] ──► [processing] ──► [shipped] ──► [delivered] (terminal)
                                         │                │
                                         └──(admin + mandatory reason)──► [cancelled] (terminal)
```

| Current Status | Allowed Next Status | Allowed Roles | Additional Validation |
|---|---|---|---|
| `pending` | `confirmed` | `farmer` (owner), `admin` | Ownership verified for `farmer` |
| `pending` | `rejected` | `farmer` (owner), `admin` | Farmer `Reject` button uses `rejected` |
| `pending` | `cancelled` | `customer` (owner), `farmer` (owner), `admin` | If `admin`, `cancellationReason` stripped length `>= 3` required |
| `confirmed` | `processing` | `farmer` (owner), `admin` | Ownership verified for `farmer` |
| `confirmed` | `cancelled` | `admin` ONLY | Mandatory `cancellationReason` (stripped length `>= 3`) across all routes |
| `processing` | `shipped` | `farmer` (owner), `admin` | Ownership verified for `farmer` |
| `processing` | `cancelled` | `admin` ONLY | Mandatory `cancellationReason` (stripped length `>= 3`) across all routes |
| `shipped` | `delivered` | `farmer` (owner), `admin` | Cancellation forbidden for ALL roles |
| `delivered` | *(none)* | — | Terminal state |
| `cancelled` | *(none)* | — | Terminal state |
| `rejected` | *(none)* | — | Terminal state |

### 3.2 Independent Payment / Refund State Machine

All orders—both `COD` and `UPI`—start at checkout with `Order.paymentStatus = 'pending'`. Client endpoints (including `POST /api/payments/record`) cannot mark an order `'paid'`. Only a cryptographically signed provider capture webhook (`POST /api/payments/webhook/capture` with validated amount, currency, status, uniqueness, and HMAC-SHA256 `X-Provider-Signature`) transitions `Order.paymentStatus` to `'paid'`, and only a verified refund webhook (`POST /api/payments/webhook/refund`) transitions `'refund_pending' -> 'refunded'`:

| Trigger | Prior `Order.paymentStatus` | Resulting `Order.paymentStatus` | `Payment` Table Synchronization |
|---|---|---|---|
| Checkout (`COD` or `UPI`) | — | `pending` | Both payment methods start uncaptured (`pending`) |
| `POST /api/payments/record` (client intent) | `pending` | `pending` | Upserts/records `'pending'` `Payment` intent (`409` if already paid/settled, `400` on amount mismatch) |
| Verified capture webhook (`captured`/`paid`) | `pending` / `failed` | `paid` | Requires valid HMAC-SHA256 signature, exact `totalAmount` & `'INR'`, unique `providerPaymentId` (`409` on replay) |
| Order `cancelled` or `rejected` | `paid` | `refund_pending` | Updates captured `Payment` rows to `'refund_pending'`; never sets `'refunded'` |
| Order `cancelled` or `rejected` | `pending` (COD or uncaptured UPI) | `pending` | No refund required; stays unpaid (`refund_pending` never set) |
| Manual admin `/api/payments/refund/confirm` | `refund_pending` | `refund_pending` | Enforces unique `refundId` (`409`) and logs `refundActorUserId`/`refundNote`, returning **`501`** without live gateway verification |
| Verified refund webhook (`refunded`) | `refund_pending` | `refunded` | Requires valid HMAC-SHA256 `X-Provider-Signature` and unique `providerRefundId`; preserves original capture `paymentId` and sets `refundId` & `refundConfirmedAt` |
| Capture/refund webhook when invalid state | Unexpected state | *(Rejected)* | Returns `400` (lifecycle/amount mismatch), `401` (invalid signature), `409` (duplicate), or `501` (unconfigured webhook secret) |

---

## 4. Computed Tracking Timeline Output Shape

For any order returned to the client (`GET /api/customer/orders/{id}` where `timeline` is required, and optionally populated in `GET /api/customer/orders` summary cards):

1. **Happy-Path Orders (`pending`, `confirmed`, `processing`, `shipped`, `delivered`)**:
   - Returns the 5 ordered milestones (`pending`, `confirmed`, `processing`, `shipped`, `delivered`), each with:
     - `status`: stage key
     - `label`: display title (`Order Placed`, `Order Confirmed`, `Processing Produce`, `Shipped`, `Delivered`)
     - `description`: concise customer-facing description
     - `state`: `"completed"` | `"current"` | `"upcoming"`
     - `timestamp`: ISO-8601 timestamp from `OrderStatusEvent` if recorded (or `order.createdAt` for `pending`, `order.updatedAt` when matching current stage on legacy orders, or `null` if unrecorded intermediate stage on a legacy order)
2. **Terminated Orders (`cancelled` or `rejected`)**:
   - Includes any recorded pre-termination milestones (`pending`, plus `confirmed`/`processing` if reached prior to admin cancel) marked `"completed"`, followed by the terminal milestone (`cancelled` or `rejected`) marked `"terminated"` with its recorded timestamp and `cancellationReason` / note.
   - Does **not** show misleading future shipping/delivery milestones as pending once terminated.

---

## 5. Flutter Client Models (`lib/models/models.dart`)

- `CustomerOrderItem`: `id`, `productId`, `productName`, `quantity`, `unit`, `unitPrice`, `subtotal`, `primaryImage`
- `OrderTimelineStep`: `status`, `label`, `description`, `state` (`completed` / `current` / `upcoming` / `terminated`), `timestamp`, `note`
- `CustomerOrder`: `id`, `orderNumber`, `farmerId`, `farmerName`, `totalAmount`, `status`, `paymentMethod`, `paymentStatus`, `deliveryAddress`, `cancellationReason`, `createdAt`, `updatedAt`, `items`, `timeline` (defaulting to `[]` if omitted on summary payloads), plus helpers `isTerminal`, `isActive`, `canCustomerCancel`, `refundStatusLabel`
