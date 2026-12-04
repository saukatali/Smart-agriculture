"""
AgriSmart FastAPI Automated Test Suite
Runs strictly against an isolated local test database (`agrismart_test`)
and refuses to run against `agrisokat`, `agrismart_db`, or any remote/production DB.
"""

import hashlib
import hmac
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FORBIDDEN_DATABASES = {"agrisokat", "agrismart_db", "prod", "production", "defaultdb"}

# Force isolated test database BEFORE importing app.core.config / app.main
for url_var in ("DATABASE_URL", "MYSQL_URL", "DB_URL", "TIDB_DATABASE_URL", "CLEARDB_DATABASE_URL"):
    os.environ.pop(url_var, None)

requested_test_db = os.environ.get("TEST_DB_NAME", "agrismart_test").strip() or "agrismart_test"
if requested_test_db.lower() in FORBIDDEN_DATABASES or "test" not in requested_test_db.lower():
    raise RuntimeError(
        f"SAFETY GUARD: Refusing unsafe TEST_DB_NAME='{requested_test_db}'. "
        "Must point to an isolated test database (e.g. 'agrismart_test')."
    )
os.environ["DB_NAME"] = requested_test_db

from sqlalchemy import create_engine, inspect, text  # noqa: E402
from sqlalchemy.engine import URL  # noqa: E402
from app.core.config import settings  # noqa: E402


def assert_safe_test_database() -> None:
    db_name = (settings.effective_db_name or "").strip().lower()
    if (
        not db_name
        or db_name in FORBIDDEN_DATABASES
        or "test" not in db_name
        or settings.is_remote_db
    ):
        raise RuntimeError(
            f"SAFETY GUARD: Refusing to run integration tests against non-isolated DB "
            f"(host='{settings.effective_db_host}', db='{settings.effective_db_name}', remote={settings.is_remote_db})."
        )


assert_safe_test_database()

# Recreate isolated `agrismart_test` schema cleanly without touching `agrisokat`
_admin_url = URL.create(
    drivername="mysql+pymysql",
    username=settings.DB_USER,
    password=settings.DB_PASSWORD,
    host=settings.DB_HOST,
    port=settings.DB_PORT,
    query={"charset": "utf8mb4"},
)
_admin_engine = create_engine(_admin_url)


def _reset_isolated_test_db() -> None:
    assert_safe_test_database()
    db_name = settings.effective_db_name
    with _admin_engine.begin() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS `{db_name}`"))
        conn.execute(
            text(
                f"CREATE DATABASE `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        )


def test_legacy_migration_upgrade() -> None:
    """Verifies `ensure_order_tracking_columns` upgrades old pre-T005 `schema.sql` tables safely."""
    from app.database.connection import engine, ensure_order_tracking_columns

    _reset_isolated_test_db()
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE `users` (`id` INT AUTO_INCREMENT PRIMARY KEY, `name` VARCHAR(255) NOT NULL)"
        ))
        conn.execute(text("INSERT INTO `users` (`id`, `name`) VALUES (3, 'Priya Legacy')"))
        conn.execute(text(
            "CREATE TABLE `orders` ("
            "`id` INT AUTO_INCREMENT PRIMARY KEY, "
            "`orderNumber` VARCHAR(100) NOT NULL UNIQUE, "
            "`customerId` INT NOT NULL, "
            "`farmerId` INT DEFAULT NULL, "
            "`totalAmount` FLOAT NOT NULL DEFAULT 0, "
            "`status` ENUM('pending', 'confirmed', 'shipped', 'delivered', 'cancelled') NOT NULL DEFAULT 'pending', "
            "`deliveryAddress` TEXT DEFAULT NULL, "
            "`paymentMethod` VARCHAR(100) DEFAULT 'COD', "
            "`paymentStatus` ENUM('pending', 'paid', 'refunded', 'failed') NOT NULL DEFAULT 'pending', "
            "`customerName` VARCHAR(255) DEFAULT NULL, "
            "`customerMobile` VARCHAR(50) DEFAULT NULL, "
            "`createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "`updatedAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"
            ") ENGINE=InnoDB"
        ))
        conn.execute(text(
            "CREATE TABLE `order_items` ("
            "`id` INT AUTO_INCREMENT PRIMARY KEY, "
            "`orderId` INT NOT NULL, "
            "`productId` INT DEFAULT NULL, "
            "`productName` VARCHAR(255) NOT NULL, "
            "`quantity` FLOAT NOT NULL DEFAULT 1, "
            "`price` FLOAT NOT NULL DEFAULT 0, "
            "`total` FLOAT NOT NULL DEFAULT 0"
            ") ENGINE=InnoDB"
        ))
        conn.execute(text(
            "CREATE TABLE `payments` ("
            "`id` INT AUTO_INCREMENT PRIMARY KEY, "
            "`orderId` INT NOT NULL, "
            "`paymentId` VARCHAR(255) DEFAULT NULL, "
            "`amount` FLOAT NOT NULL DEFAULT 0, "
            "`currency` VARCHAR(10) DEFAULT 'INR', "
            "`status` ENUM('pending', 'completed', 'paid', 'refunded', 'failed') NOT NULL DEFAULT 'pending', "
            "`method` VARCHAR(50) DEFAULT 'COD'"
            ") ENGINE=InnoDB"
        ))
        conn.execute(text(
            "INSERT INTO `orders` (`id`, `orderNumber`, `customerId`, `farmerId`, `totalAmount`, `status`, `paymentMethod`, `paymentStatus`) "
            "VALUES (10, 'ORD-OLD-10', 3, 1, 200, 'confirmed', 'UPI', 'paid'), "
            "(11, 'ORD-OLD-11', 3, 1, 150, 'confirmed', 'UPI', 'paid')"
        ))
        conn.execute(text(
            "INSERT INTO `order_items` (`id`, `orderId`, `productId`, `productName`, `quantity`, `price`, `total`) "
            "VALUES (1, 10, 4, 'Organic Tomatoes', 5, 40, 200)"
        ))
        conn.execute(text(
            "INSERT INTO `payments` (`id`, `orderId`, `paymentId`, `amount`, `currency`, `status`, `method`) "
            "VALUES (1, 10, NULL, 200, 'INR', 'paid', 'UPI'), "
            "(2, 11, 'pay_legacy_11', 150, 'INR', 'paid', 'UPI')"
        ))

    ensure_order_tracking_columns(engine)
    ensure_order_tracking_columns(engine)  # Idempotency second pass

    insp = inspect(engine)
    order_cols = {c["name"]: c["type"] for c in insp.get_columns("orders")}
    assert "cancellationReason" in order_cols
    assert "itemsJson" in order_cols
    assert {"processing", "rejected"}.issubset(set(order_cols["status"].enums))
    assert "refund_pending" in set(order_cols["paymentStatus"].enums)

    item_cols = {c["name"] for c in insp.get_columns("order_items")}
    assert "unitPrice" in item_cols and "subtotal" in item_cols

    pay_cols = {c["name"]: c["type"] for c in insp.get_columns("payments")}
    assert "refund_pending" in set(pay_cols["status"].enums)
    assert {"refundId", "refundActorUserId", "refundNote", "refundConfirmedAt"}.issubset(set(pay_cols))

    pay_indexes = insp.get_indexes("payments")
    unique_single_cols = {
        idx["column_names"][0]
        for idx in pay_indexes
        if idx.get("unique") and len(idx.get("column_names") or []) == 1
    }
    assert {"paymentId", "refundId"}.issubset(unique_single_cols), (
        f"Expected unique indexes on paymentId and refundId, got: {pay_indexes}"
    )

    with engine.connect() as conn:
        row = conn.execute(text("SELECT `unitPrice`, `subtotal` FROM `order_items` WHERE `id` = 1")).fetchone()
        assert float(row[0]) == 40.0 and float(row[1]) == 200.0
        pay_rows = conn.execute(text("SELECT `id`, `paymentId`, `amount` FROM `payments` ORDER BY `id` ASC")).fetchall()
        assert len(pay_rows) == 2 and pay_rows[0][1] is None and pay_rows[1][1] == "pay_legacy_11"

    # Verify duplicate existing non-NULL paymentId aborts safely WITHOUT deleting or altering data
    _reset_isolated_test_db()
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE `payments` ("
            "`id` INT AUTO_INCREMENT PRIMARY KEY, "
            "`orderId` INT NOT NULL, "
            "`paymentId` VARCHAR(255) DEFAULT NULL, "
            "`amount` FLOAT NOT NULL DEFAULT 0, "
            "`currency` VARCHAR(10) DEFAULT 'INR', "
            "`status` ENUM('pending', 'completed', 'paid', 'refunded', 'failed') NOT NULL DEFAULT 'pending', "
            "`method` VARCHAR(50) DEFAULT 'UPI'"
            ") ENGINE=InnoDB"
        ))
        conn.execute(text(
            "INSERT INTO `payments` (`id`, `orderId`, `paymentId`, `amount`, `status`, `method`) "
            "VALUES (1, 10, 'pay_dup_conflict', 100, 'paid', 'UPI'), "
            "(2, 11, 'pay_dup_conflict', 100, 'paid', 'UPI')"
        ))

    dup_blocked = False
    try:
        ensure_order_tracking_columns(engine)
    except RuntimeError as exc:
        dup_blocked = True
        assert "pay_dup_conflict" in str(exc) and "1,2" in str(exc).replace(" ", "")
    assert dup_blocked, "Migration must stop safely when duplicate paymentId rows exist!"

    with engine.connect() as conn:
        preserved = conn.execute(text("SELECT `id`, `paymentId` FROM `payments` ORDER BY `id` ASC")).fetchall()
        assert len(preserved) == 2 and preserved[0][1] == "pay_dup_conflict" and preserved[1][1] == "pay_dup_conflict"

    insp_dup = inspect(engine)
    dup_unique_cols = {
        idx["column_names"][0]
        for idx in insp_dup.get_indexes("payments")
        if idx.get("unique") and len(idx.get("column_names") or []) == 1
    }
    assert "refundId" in dup_unique_cols, "Non-conflicting Phase-1 refundId unique index should still apply!"
    assert "paymentId" not in dup_unique_cols, "Conflicting paymentId unique index must stay blocked!"

    print(" -> Legacy pre-T005 schema upgrade, unique indexes & duplicate-stop guard (isolated): OK")


print("==================================================")
print(f"  ISOLATED TEST DB: {settings.effective_db_name} @ {settings.effective_db_host}")
print("==================================================")
test_legacy_migration_upgrade()
_reset_isolated_test_db()

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.database.connection import SessionLocal  # noqa: E402
from app.models.order import Order, OrderItem, OrderStatusEvent  # noqa: E402
from app.models.cart import CartItem  # noqa: E402
from app.models.notification import Notification  # noqa: E402
from app.models.payment import Payment  # noqa: E402
from app.models.product import Product  # noqa: E402
from app.models.user import User  # noqa: E402
from app.core.security import create_access_token, get_password_hash  # noqa: E402


def _create_direct_order(headers: dict, product_id: int, farmer_id: int, payment_method: str) -> dict:
    r = client.post(
        "/api/customer/checkout",
        headers=headers,
        json={
            "deliveryAddress": "402 Nilkanth Greens, Ahmedabad",
            "paymentMethod": payment_method,
            "directItem": {
                "productId": product_id,
                "productName": "Organic Tomatoes" if product_id == 4 else "Groundnuts",
                "quantity": 2.0,
                "price": 40.0 if product_id == 4 else 60.0,
                "farmerId": farmer_id,
            },
        },
    )
    assert r.status_code == 201, f"Direct checkout failed: {r.text}"
    return r.json()["order"]


client: TestClient


def test_suite():
    global client
    assert_safe_test_database()

    with TestClient(app) as tc:
        client = tc

        print("==================================================")
        print("  RUNNING AGRISMART FASTAPI AUTOMATED TEST SUITE  ")
        print("==================================================")

        # Verify seeder populated clean isolated DB (T004)
        db = SessionLocal()
        try:
            assert db.query(OrderItem).count() >= 6, "Expected seeded order_items in fresh agrismart_test"
            assert db.query(OrderStatusEvent).count() >= 5, "Expected seeded pending order_status_events"
        finally:
            db.close()

        # 1. Health & Docs
        print("\n[1/8] Testing Health & Documentation Endpoints...")
        assert client.get("/").status_code == 200
        assert client.head("/").status_code == 200
        health_res = client.get("/health")
        assert health_res.status_code == 200
        assert health_res.json()["database"]["name"] == settings.effective_db_name
        assert client.head("/health").status_code == 200
        assert client.get("/api/health").status_code == 200
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/docs").status_code == 200
        assert client.get("/redoc").status_code == 200
        print(" -> Health & OpenAPI probes (on agrismart_test): OK")

        # 2. Authentication
        print("\n[2/8] Testing Authentication Endpoints...")
        r = client.post("/api/auth/login", json={
            "email": "rajesh.farmer@agrismart.com",
            "password": "Farmer@123"
        })
        assert r.status_code == 200, f"Farmer login failed: {r.text}"
        farmer_data = r.json()
        farmer_token = farmer_data.get("token") or farmer_data.get("access_token")
        farmer_headers = {"Authorization": f"Bearer {farmer_token}"}

        r = client.post("/api/auth/login", json={
            "email": "admin@agrismart.com",
            "password": "Admin@123"
        })
        assert r.status_code == 200, f"Admin login failed: {r.text}"
        admin_data = r.json()
        admin_token = admin_data.get("token") or admin_data.get("access_token")
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        r = client.post("/api/auth/login", json={
            "email": "priya.customer@agrismart.com",
            "password": "Customer@123"
        })
        assert r.status_code == 200, f"Customer login failed: {r.text}"
        customer_data = r.json()
        customer_token = customer_data.get("token") or customer_data.get("access_token")
        customer_headers = {"Authorization": f"Bearer {customer_token}"}

        assert client.post("/api/auth/token", data={
            "username": "rajesh.farmer@agrismart.com",
            "password": "Farmer@123"
        }).status_code == 200
        assert client.get("/api/auth/me", headers=farmer_headers).status_code == 200
        print(" -> Auth login, OAuth2 token & /me: OK")

        # 3. Farmer Endpoints
        print("\n[3/8] Testing Farmer Endpoints...")
        assert client.get("/api/farmer/dashboard", headers=farmer_headers).status_code == 200
        assert client.get("/api/farmer/sales-history", headers=farmer_headers).status_code == 200
        assert client.get("/api/farmer/products", headers=farmer_headers).status_code == 200
        assert client.get("/api/farmer/orders", headers=farmer_headers).status_code == 200

        # Farmer creates, updates, and deletes their own product
        f_prod_res = client.post(
            "/api/farmer/products",
            headers=farmer_headers,
            json={
                "categoryId": 1,
                "name": "Temp Test Chili",
                "pricePerKg": 95.0,
                "availableQuantity": 50.0,
                "unit": "kg",
                "qualityGrade": "Grade A",
            },
        )
        assert f_prod_res.status_code == 201, f"Farmer product create failed: {f_prod_res.text}"
        f1_temp_prod_id = f_prod_res.json()["product"]["id"]
        assert client.put(f"/api/farmer/products/{f1_temp_prod_id}", headers=farmer_headers, json={"pricePerKg": 100.0}).status_code == 200

        # Admin and customer users MUST be denied (403) on EVERY farmer-only endpoint
        for denied_headers in (admin_headers, customer_headers):
            assert client.get("/api/farmer/dashboard", headers=denied_headers).status_code == 403
            assert client.get("/api/farmer/sales-history", headers=denied_headers).status_code == 403
            assert client.get("/api/farmer/products", headers=denied_headers).status_code == 403
            assert client.post("/api/farmer/products", headers=denied_headers, json={"categoryId": 1, "name": "Blocked", "pricePerKg": 10.0, "availableQuantity": 5.0}).status_code == 403
            assert client.put(f"/api/farmer/products/{f1_temp_prod_id}", headers=denied_headers, json={"pricePerKg": 5.0}).status_code == 403
            assert client.delete(f"/api/farmer/products/{f1_temp_prod_id}", headers=denied_headers).status_code == 403
            assert client.get("/api/farmer/orders", headers=denied_headers).status_code == 403
            assert client.put("/api/farmer/orders/1/status", headers=denied_headers, json={"status": "confirmed"}).status_code == 403

        # Farmer #1 can delete their own product, but cannot update/delete Farmer #2's productId=7
        assert client.delete(f"/api/farmer/products/{f1_temp_prod_id}", headers=farmer_headers).status_code == 200
        assert client.put("/api/farmer/products/7", headers=farmer_headers, json={"pricePerKg": 99.0}).status_code == 403
        assert client.delete("/api/farmer/products/7", headers=farmer_headers).status_code == 403
        print(" -> Strict farmer-only authorization (admin/customer 403) & ownership guard: OK")

        # 4. Customer Endpoints & Multi-Farmer Cart Guard
        print("\n[4/8] Testing Customer Marketplace, Multi-Farmer Guard & Orders...")
        assert client.get("/api/customer/categories").status_code == 200
        products = client.get("/api/customer/products").json().get("products", [])
        assert len(products) >= 7
        assert client.get("/api/customer/farmers").status_code == 200

        # Add mixed-farmer items (Product 7 Farmer #2 + Product 4 Farmer #1) -> checkout must reject (400)
        assert client.post("/api/customer/cart", headers=customer_headers, json={"productId": 7, "quantity": 1.0}).status_code == 200
        assert client.post("/api/customer/cart", headers=customer_headers, json={"productId": 4, "quantity": 1.0}).status_code == 200
        mixed_res = client.post("/api/customer/checkout", headers=customer_headers, json={
            "deliveryAddress": "402 Nilkanth Greens, Ahmedabad",
            "paymentMethod": "COD"
        })
        assert mixed_res.status_code == 400, f"Expected 400 for mixed-farmer cart, got {mixed_res.status_code}: {mixed_res.text}"
        print(" -> Mixed-farmer cart checkout rejected (400): OK")

        # Remove Farmer #1 item so single-farmer Farmer #2 checkout succeeds
        cart_rows = client.get("/api/customer/cart", headers=customer_headers).json()["items"]
        for row in cart_rows:
            if row["productId"] == 4:
                assert client.delete(f"/api/customer/cart/{row['id']}", headers=customer_headers).status_code == 200

        r = client.post("/api/customer/checkout", headers=customer_headers, json={
            "deliveryAddress": "402 Nilkanth Greens, Ahmedabad",
            "paymentMethod": "UPI"
        })
        assert r.status_code == 201, f"Checkout failed: {r.text}"
        assert r.json()["order"]["paymentStatus"] == "pending", "UPI checkout must start in paymentStatus='pending'"
        farmer2_order_id = r.json()["order"]["id"]

        t0 = time.perf_counter()
        r = client.get("/api/customer/orders", headers=customer_headers)
        elapsed = time.perf_counter() - t0
        assert r.status_code == 200
        assert elapsed < 2.0, f"SC-001 violation: {elapsed:.3f}s"
        customer_orders = r.json().get("orders", [])
        assert len(customer_orders) > 0 and "items" in customer_orders[0] and "timeline" in customer_orders[0]
        print(f" -> Single-farmer checkout & GET /api/customer/orders ({len(customer_orders)} orders in {elapsed*1000:.1f}ms): OK")

        # 5. Admin Endpoints
        print("\n[5/8] Testing Admin Control Center Endpoints...")
        assert client.get("/api/admin/dashboard", headers=admin_headers).status_code == 200
        assert client.get("/api/admin/moderation", headers=admin_headers).status_code == 200
        assert client.get("/api/admin/compliance", headers=admin_headers).status_code == 200
        admin_orders = client.get("/api/admin/orders", headers=admin_headers).json().get("orders", [])
        assert admin_orders and "items" in admin_orders[0] and "paymentStatus" in admin_orders[0]
        assert client.post("/api/admin/broadcast", headers=admin_headers, json={
            "title": "Test Advisory",
            "message": "Isolated test database broadcast check.",
            "targetRole": "all"
        }).status_code == 200
        print(f" -> Admin control center & all orders ({len(admin_orders)} orders): OK")

        # 6. Insights & AI Endpoints
        print("\n[6/8] Testing AI Insights & Recommendations Endpoints...")
        assert client.get("/api/insights/predictions?window=30d").status_code == 200
        recs = client.get("/api/insights/recommendations").json().get("recommendations", [])
        if recs:
            assert client.post(f"/api/insights/apply-strategy/{recs[0]['id']}", headers=farmer_headers).status_code == 200
        print(" -> AI insights endpoints: OK")

        # 7. Notifications Isolation
        print("\n[7/8] Testing Notifications & Ownership...")
        farmer_notifs = client.get("/api/notifications", headers=farmer_headers).json().get("notifications", [])
        farmer_only_notif = next((n for n in farmer_notifs if n["userId"] == farmer_data["user"]["id"]), None)
        if farmer_only_notif:
            assert client.put(f"/api/notifications/{farmer_only_notif['id']}/read", headers=customer_headers).status_code == 403
        print(" -> Notifications read & cross-user isolation (403): OK")

        # 8. Order History, Authorization Matrix, Payment Sync & Refund Safety
        print("\n[8/8] Testing Authorization Matrix, Transitions, Cancellations & Refund Safety...")

        # 8a. Cross-customer & customer-cancel authorization matrix
        assert client.get(f"/api/customer/orders/{farmer2_order_id}", headers=farmer_headers).status_code == 403
        assert client.post(f"/api/customer/orders/{farmer2_order_id}/cancel", headers=farmer_headers).status_code == 403

        # Assigned farmer #1 MUST NOT cancel a Farmer #1 order via customer endpoint
        cust_cancel_auth_order = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="COD")
        cust_cancel_auth_id = cust_cancel_auth_order["id"]
        assert client.post(f"/api/customer/orders/{cust_cancel_auth_id}/cancel", headers=farmer_headers).status_code == 403
        assert client.post(f"/api/customer/orders/{cust_cancel_auth_id}/cancel", headers=admin_headers).status_code == 403

        # 8b. Cross-farmer ownership check & unassigned farmerId=None rejection
        assert client.put(f"/api/farmer/orders/{farmer2_order_id}/status", headers=farmer_headers, json={"status": "confirmed"}).status_code == 403
        assert client.put(f"/api/orders/{farmer2_order_id}/status", headers=farmer_headers, json={"status": "confirmed"}).status_code == 403

        db = SessionLocal()
        try:
            orphan_order = Order(
                orderNumber=f"ORD-ORPHAN-{int(time.time())}",
                customerId=customer_data["user"]["id"],
                farmerId=None,
                totalAmount=100.0,
                status="pending",
                paymentMethod="COD",
                paymentStatus="pending",
            )
            db.add(orphan_order)
            other_customer = User(
                name="Other Customer",
                email=f"other.customer.{int(time.time())}@agrismart.com",
                password=get_password_hash("Pass@123"),
                role="customer",
            )
            db.add(other_customer)
            unknown_user = User(
                name="Unknown Role",
                email=f"unknown.{int(time.time())}@agrismart.com",
                password=get_password_hash("Pass@123"),
                role="guest_other",
            )
            db.add(unknown_user)
            db.commit()
            db.refresh(orphan_order)
            db.refresh(other_customer)
            db.refresh(unknown_user)
            orphan_id = orphan_order.id
            other_cust_token = create_access_token({"id": other_customer.id, "role": other_customer.role})
            other_cust_headers = {"Authorization": f"Bearer {other_cust_token}"}
            unknown_token = create_access_token({"id": unknown_user.id, "role": unknown_user.role})
            unknown_headers = {"Authorization": f"Bearer {unknown_token}"}
        finally:
            db.close()

        # Another customer and unknown role cannot cancel customer #1's pending order
        assert client.post(f"/api/customer/orders/{cust_cancel_auth_id}/cancel", headers=other_cust_headers).status_code == 403
        assert client.post(f"/api/customer/orders/{cust_cancel_auth_id}/cancel", headers=unknown_headers).status_code == 403
        # Owning customer CAN cancel their own pending order
        cust_cancel_ok = client.post(f"/api/customer/orders/{cust_cancel_auth_id}/cancel", headers=customer_headers)
        assert cust_cancel_ok.status_code == 200
        assert cust_cancel_ok.json()["order"]["status"] == "cancelled"

        assert client.put(f"/api/farmer/orders/{orphan_id}/status", headers=farmer_headers, json={"status": "confirmed"}).status_code == 403
        assert client.put(f"/api/orders/{orphan_id}/status", headers=unknown_headers, json={"status": "cancelled"}).status_code == 403
        print(" -> Cross-user, cross-farmer, farmer-on-customer-route, farmerId=None, and unknown-role rejections (403): OK")

        # 8c. Role boundaries on status routes: Admins blocked from farmer/generic status routes & fulfillment advances
        f1_order = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="cod")
        f1_id = f1_order["id"]
        assert f1_order["paymentMethod"] == "COD" and f1_order["paymentStatus"] == "pending"  # lowercase 'cod' normalized!
        assert client.put(f"/api/orders/{f1_id}/status", headers=admin_headers, json={"status": "confirmed"}).status_code == 403
        assert client.put(f"/api/orders/{f1_id}/status", headers=admin_headers, json={"status": "cancelled", "reason": "Admin try wrong route"}).status_code == 403
        assert client.put(f"/api/farmer/orders/{f1_id}/status", headers=admin_headers, json={"status": "cancelled", "reason": "Admin try farmer route"}).status_code == 403
        assert client.put(f"/api/orders/{f1_id}/status", headers=customer_headers, json={"status": "confirmed"}).status_code == 403
        assert client.put(f"/api/farmer/orders/{f1_id}/status", headers=farmer_headers, json={"status": "shipped"}).status_code == 400

        for next_stage in ["confirmed", "processing", "shipped", "delivered"]:
            assert client.put(f"/api/farmer/orders/{f1_id}/status", headers=farmer_headers, json={"status": next_stage}).status_code == 200
        assert client.put(f"/api/farmer/orders/{f1_id}/status", headers=farmer_headers, json={"status": "pending"}).status_code == 400
        assert client.post(f"/api/admin/orders/{f1_id}/cancel", headers=admin_headers, json={"reason": "Too late"}).status_code == 400

        detail = client.get(f"/api/customer/orders/{f1_id}", headers=customer_headers).json()["order"]
        assert [s["status"] for s in detail["timeline"]] == ["pending", "confirmed", "processing", "shipped", "delivered"]
        assert all(s["state"] == "completed" and s["timestamp"] is not None for s in detail["timeline"])
        print(" -> COD normalization, role-scoped route checks & 5-stage Farmer transitions: OK")

        # 8d. Farmer Reject -> rejected (COD keeps paymentStatus=pending)
        rej_id = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="COD")["id"]
        rej_res = client.put(f"/api/farmer/orders/{rej_id}/status", headers=farmer_headers, json={"status": "rejected"})
        assert rej_res.status_code == 200
        assert rej_res.json()["order"]["status"] == "rejected"
        assert rej_res.json()["order"]["paymentStatus"] == "pending"
        assert rej_res.json()["order"]["timeline"][-1]["state"] == "terminated"

        # 8e. Payment recording ownership, amount check, pending-only policy, & uncaptured UPI cancellation
        intent_order = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="UPI")
        assert intent_order["paymentStatus"] == "pending"
        assert client.post("/api/payments/record", headers=farmer_headers, json={"orderId": intent_order["id"], "amount": 80.0, "method": "UPI"}).status_code == 403
        assert client.post("/api/payments/record", headers=customer_headers, json={"orderId": intent_order["id"], "amount": 10.0, "method": "UPI"}).status_code == 400
        rec_ok = client.post("/api/payments/record", headers=customer_headers, json={"orderId": intent_order["id"], "amount": 80.0, "method": "UPI"})
        assert rec_ok.status_code == 200 and rec_ok.json()["paymentStatus"] == "pending"
        # Repeat intent call reuses pending row; order MUST still be pending (never trusted client 'paid')
        assert client.post("/api/payments/record", headers=customer_headers, json={"orderId": intent_order["id"], "amount": 80.0, "method": "UPI"}).status_code == 200
        db = SessionLocal()
        try:
            assert db.query(Payment).filter(Payment.orderId == intent_order["id"]).count() == 1
        finally:
            db.close()
        assert client.get(f"/api/customer/orders/{intent_order['id']}", headers=customer_headers).json()["order"]["paymentStatus"] == "pending"

        # Cancelling an uncaptured UPI order keeps paymentStatus='pending' (no refund initiated)
        uncap_cancel = client.post(f"/api/customer/orders/{intent_order['id']}/cancel", headers=customer_headers)
        assert uncap_cancel.status_code == 200
        assert uncap_cancel.json()["order"]["status"] == "cancelled"
        assert uncap_cancel.json()["order"]["paymentStatus"] == "pending"

        # 8f. Verified Payment Capture Webhook + Refund Safety
        cust_cod_id = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="COD")["id"]
        r = client.post(f"/api/customer/orders/{cust_cod_id}/cancel", headers=customer_headers)
        assert r.status_code == 200 and r.json()["order"]["status"] == "cancelled" and r.json()["order"]["paymentStatus"] == "pending"

        upi_id = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="UPI")["id"]
        assert client.post("/api/payments/record", headers=customer_headers, json={"orderId": upi_id, "amount": 80.0, "method": "UPI"}).status_code == 200
        second_upi_id = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="UPI")["id"]
        failed_upi_id = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="UPI")["id"]

        capture_payload_ok = json.dumps({
            "orderId": upi_id,
            "providerPaymentId": "pay_upi_live_001",
            "amount": 80.0,
            "currency": "INR",
            "status": "captured",
        }).encode("utf-8")

        # Unconfigured secret -> 501
        assert client.post("/api/payments/webhook/capture", content=capture_payload_ok, headers={"Content-Type": "application/json"}).status_code == 501

        prev_secret = settings.PAYMENT_GATEWAY_WEBHOOK_SECRET
        settings.PAYMENT_GATEWAY_WEBHOOK_SECRET = "isolated_test_webhook_secret"
        try:
            def _sign(body: bytes) -> str:
                return hmac.new(b"isolated_test_webhook_secret", body, hashlib.sha256).hexdigest()

            # Invalid signature -> 401
            assert client.post(
                "/api/payments/webhook/capture",
                content=capture_payload_ok,
                headers={"Content-Type": "application/json", "X-Provider-Signature": "wrong"},
            ).status_code == 401

            # Amount mismatch -> 400; currency mismatch -> 400; cancelled order -> 400
            bad_amt = json.dumps({"orderId": upi_id, "providerPaymentId": "pay_bad_amt", "amount": 1.0, "currency": "INR", "status": "captured"}).encode("utf-8")
            assert client.post("/api/payments/webhook/capture", content=bad_amt, headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(bad_amt)}).status_code == 400

            bad_cur = json.dumps({"orderId": upi_id, "providerPaymentId": "pay_bad_cur", "amount": 80.0, "currency": "USD", "status": "captured"}).encode("utf-8")
            assert client.post("/api/payments/webhook/capture", content=bad_cur, headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(bad_cur)}).status_code == 400

            cancelled_cap = json.dumps({"orderId": cust_cod_id, "providerPaymentId": "pay_cancelled", "amount": 80.0, "currency": "INR", "status": "captured"}).encode("utf-8")
            assert client.post("/api/payments/webhook/capture", content=cancelled_cap, headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(cancelled_cap)}).status_code == 400

            # Non-capture intermediate status keeps pending
            init_cap = json.dumps({"orderId": upi_id, "providerPaymentId": "pay_init_1", "amount": 80.0, "currency": "INR", "status": "initiated"}).encode("utf-8")
            assert client.post("/api/payments/webhook/capture", content=init_cap, headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(init_cap)}).json()["order"]["paymentStatus"] == "pending"

            # Valid signed capture webhook -> 200 paid, reuses pending Payment row
            cap_res = client.post(
                "/api/payments/webhook/capture",
                content=capture_payload_ok,
                headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(capture_payload_ok)},
            )
            assert cap_res.status_code == 200, f"Verified capture webhook failed: {cap_res.text}"
            assert cap_res.json()["order"]["paymentStatus"] == "paid"
            assert cap_res.json()["payment"]["paymentId"] == "pay_upi_live_001"
            assert cap_res.json().get("duplicate") is False

            # Exact duplicate capture replay (same orderId + same paymentId) -> HTTP 200 idempotent ACK, zero duplicate Payment/Notification
            dup_cap_res = client.post(
                "/api/payments/webhook/capture",
                content=capture_payload_ok,
                headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(capture_payload_ok)},
            )
            assert dup_cap_res.status_code == 200, f"Exact duplicate capture should return 200 ACK, got {dup_cap_res.text}"
            assert dup_cap_res.json()["duplicate"] is True
            assert dup_cap_res.json()["order"]["paymentStatus"] == "paid"
            db = SessionLocal()
            try:
                assert db.query(Payment).filter(Payment.orderId == upi_id).count() == 1
                cap_notifs = (
                    db.query(Notification)
                    .filter(
                        Notification.userId == customer_data["user"]["id"],
                        Notification.type == "payment",
                        Notification.message.contains("pay_upi_live_001"),
                    )
                    .count()
                )
                assert cap_notifs == 1, f"Expected 1 capture notification, got {cap_notifs}"
            finally:
                db.close()

            # Conflicting capture webhook (different paymentId on already-paid order, or paymentId reused on another order) -> 409
            diff_pid = json.dumps({"orderId": upi_id, "providerPaymentId": "pay_upi_live_002", "amount": 80.0, "currency": "INR", "status": "captured"}).encode("utf-8")
            assert client.post("/api/payments/webhook/capture", content=diff_pid, headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(diff_pid)}).status_code == 409
            cross_pid = json.dumps({"orderId": second_upi_id, "providerPaymentId": "pay_upi_live_001", "amount": 80.0, "currency": "INR", "status": "captured"}).encode("utf-8")
            assert client.post("/api/payments/webhook/capture", content=cross_pid, headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(cross_pid)}).status_code == 409

            # Concurrent duplicate capture webhook test -> single Payment record & single Notification
            conc_order_id = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="UPI")["id"]
            conc_payload = json.dumps({"orderId": conc_order_id, "providerPaymentId": "pay_upi_conc_001", "amount": 80.0, "currency": "INR", "status": "captured"}).encode("utf-8")
            conc_headers = {"Content-Type": "application/json", "X-Provider-Signature": _sign(conc_payload)}
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_a = pool.submit(client.post, "/api/payments/webhook/capture", content=conc_payload, headers=conc_headers)
                f_b = pool.submit(client.post, "/api/payments/webhook/capture", content=conc_payload, headers=conc_headers)
                r_a, r_b = f_a.result(), f_b.result()
            assert r_a.status_code == 200 and r_b.status_code == 200
            assert sorted([r_a.json().get("duplicate"), r_b.json().get("duplicate")]) == [False, True]
            db = SessionLocal()
            try:
                assert db.query(Payment).filter(Payment.orderId == conc_order_id).count() == 1
                assert db.query(Notification).filter(Notification.type == "payment", Notification.message.contains("pay_upi_conc_001")).count() == 1
            finally:
                db.close()

            # Failed payment capture webhook sets 'failed' (not 'paid')
            fail_cap = json.dumps({"orderId": failed_upi_id, "providerPaymentId": "pay_fail_001", "amount": 80.0, "currency": "INR", "status": "failed"}).encode("utf-8")
            fail_res = client.post("/api/payments/webhook/capture", content=fail_cap, headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(fail_cap)})
            assert fail_res.status_code == 200 and fail_res.json()["order"]["paymentStatus"] == "failed"

            # Capture second_upi_id so we can test duplicate refundId conflict after cancellation
            sec_cap = json.dumps({"orderId": second_upi_id, "providerPaymentId": "pay_upi_live_sec", "amount": 80.0, "currency": "INR", "status": "captured"}).encode("utf-8")
            assert client.post("/api/payments/webhook/capture", content=sec_cap, headers={"Content-Type": "application/json", "X-Provider-Signature": _sign(sec_cap)}).status_code == 200
        finally:
            settings.PAYMENT_GATEWAY_WEBHOOK_SECRET = prev_secret

        # Cancel captured UPI orders -> refund_pending
        r = client.post(f"/api/customer/orders/{upi_id}/cancel", headers=customer_headers, json={"reason": "Changed mind"})
        assert r.status_code == 200 and r.json()["order"]["paymentStatus"] == "refund_pending"
        assert client.post(f"/api/customer/orders/{second_upi_id}/cancel", headers=customer_headers).json()["order"]["paymentStatus"] == "refund_pending"

        # Non-admin rejected (403); whitespace rejected (422)
        assert client.post("/api/payments/refund/confirm", headers=customer_headers, json={"orderId": upi_id, "providerRefundId": "rfnd_unauth"}).status_code == 403
        assert client.post("/api/payments/refund/confirm", headers=admin_headers, json={"orderId": upi_id, "providerRefundId": "   "}).status_code == 422

        # Admin manual confirm logs refundId returning 501 and keeps refund_pending
        manual_res = client.post(
            "/api/payments/refund/confirm",
            headers=admin_headers,
            json={"orderId": upi_id, "providerRefundId": "rfnd_manual_987654", "note": "Logged by admin"},
        )
        assert manual_res.status_code == 501
        assert manual_res.json()["order"]["paymentStatus"] == "refund_pending"
        assert manual_res.json()["payment"]["status"] == "refund_pending"
        assert manual_res.json()["payment"]["refundId"] == "rfnd_manual_987654"
        assert manual_res.json()["payment"]["paymentId"] == "pay_upi_live_001"
        assert manual_res.json()["payment"]["refundActorUserId"] == admin_data["user"]["id"]

        # Duplicate refund reference ID across orders -> 409 Conflict
        dup_res = client.post(
            "/api/payments/refund/confirm",
            headers=admin_headers,
            json={"orderId": second_upi_id, "providerRefundId": "rfnd_manual_987654"},
        )
        assert dup_res.status_code == 409

        # Signed refund webhook transitions refund_pending -> refunded and preserves paymentId
        webhook_payload = json.dumps({
            "orderId": upi_id,
            "providerRefundId": "rfnd_manual_987654",
            "status": "refunded",
            "note": "Settled by UPI gateway",
        }).encode("utf-8")
        assert client.post("/api/payments/webhook/refund", content=webhook_payload, headers={"Content-Type": "application/json"}).status_code == 501

        prev_secret = settings.PAYMENT_GATEWAY_WEBHOOK_SECRET
        settings.PAYMENT_GATEWAY_WEBHOOK_SECRET = "isolated_test_webhook_secret"
        try:
            assert client.post(
                "/api/payments/webhook/refund",
                content=webhook_payload,
                headers={"Content-Type": "application/json", "X-Provider-Signature": "bad_sig"},
            ).status_code == 401

            good_sig = hmac.new(b"isolated_test_webhook_secret", webhook_payload, hashlib.sha256).hexdigest()
            hook_ok = client.post(
                "/api/payments/webhook/refund",
                content=webhook_payload,
                headers={"Content-Type": "application/json", "X-Provider-Signature": good_sig},
            )
            assert hook_ok.status_code == 200, f"Verified refund webhook failed: {hook_ok.text}"
            assert hook_ok.json()["order"]["paymentStatus"] == "refunded"
            assert hook_ok.json()["payment"]["status"] == "refunded"
            assert hook_ok.json()["payment"]["paymentId"] == "pay_upi_live_001"
            assert hook_ok.json()["payment"]["refundId"] == "rfnd_manual_987654"
            assert hook_ok.json().get("duplicate") is False

            # Exact duplicate refund webhook replay -> HTTP 200 idempotent ACK, zero duplicate Payment/Notification
            hook_dup = client.post(
                "/api/payments/webhook/refund",
                content=webhook_payload,
                headers={"Content-Type": "application/json", "X-Provider-Signature": good_sig},
            )
            assert hook_dup.status_code == 200, f"Exact duplicate refund webhook should return 200 ACK, got {hook_dup.text}"
            assert hook_dup.json()["duplicate"] is True
            assert hook_dup.json()["order"]["paymentStatus"] == "refunded"

            # Duplicate capture webhook even AFTER refund settled still returns safe 200 ACK without downgrading refund state
            late_cap_sig = hmac.new(b"isolated_test_webhook_secret", capture_payload_ok, hashlib.sha256).hexdigest()
            late_cap = client.post(
                "/api/payments/webhook/capture",
                content=capture_payload_ok,
                headers={"Content-Type": "application/json", "X-Provider-Signature": late_cap_sig},
            )
            assert late_cap.status_code == 200 and late_cap.json()["duplicate"] is True
            assert late_cap.json()["order"]["paymentStatus"] == "refunded"

            # Conflicting refundId on already-refunded order -> 409
            conflict_rfnd = json.dumps({"orderId": upi_id, "providerRefundId": "rfnd_other_999", "status": "refunded"}).encode("utf-8")
            conflict_rfnd_sig = hmac.new(b"isolated_test_webhook_secret", conflict_rfnd, hashlib.sha256).hexdigest()
            assert client.post(
                "/api/payments/webhook/refund",
                content=conflict_rfnd,
                headers={"Content-Type": "application/json", "X-Provider-Signature": conflict_rfnd_sig},
            ).status_code == 409

            db = SessionLocal()
            try:
                assert db.query(Payment).filter(Payment.orderId == upi_id).count() == 1
                assert db.query(Notification).filter(Notification.userId == customer_data["user"]["id"], Notification.type == "payment", Notification.message.contains("rfnd_manual_987654")).count() == 1
            finally:
                db.close()
        finally:
            settings.PAYMENT_GATEWAY_WEBHOOK_SECRET = prev_secret
        print(" -> Pending UPI, idempotent capture/refund webhooks, concurrency & 501 refund safety: OK")

        # 8g. Admin cancel Confirmed captured UPI order (reason required) & Shipped cutoff
        adm_id = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="UPI")["id"]
        prev_secret = settings.PAYMENT_GATEWAY_WEBHOOK_SECRET
        settings.PAYMENT_GATEWAY_WEBHOOK_SECRET = "isolated_test_webhook_secret"
        try:
            adm_cap = json.dumps({"orderId": adm_id, "providerPaymentId": "pay_adm_live_001", "amount": 80.0, "currency": "INR", "status": "captured"}).encode("utf-8")
            adm_sig = hmac.new(b"isolated_test_webhook_secret", adm_cap, hashlib.sha256).hexdigest()
            assert client.post("/api/payments/webhook/capture", content=adm_cap, headers={"Content-Type": "application/json", "X-Provider-Signature": adm_sig}).status_code == 200
        finally:
            settings.PAYMENT_GATEWAY_WEBHOOK_SECRET = prev_secret
        assert client.put(f"/api/farmer/orders/{adm_id}/status", headers=farmer_headers, json={"status": "confirmed"}).status_code == 200
        assert client.post(f"/api/customer/orders/{adm_id}/cancel", headers=customer_headers).status_code == 400
        assert client.post(f"/api/admin/orders/{adm_id}/cancel", headers=admin_headers, json={"reason": "   "}).status_code == 422

        adm_cancel = client.post(
            f"/api/admin/orders/{adm_id}/cancel",
            headers=admin_headers,
            json={"reason": "Cold storage power outage"},
        )
        assert adm_cancel.status_code == 200 and adm_cancel.json()["order"]["paymentStatus"] == "refund_pending"

        ship_id = _create_direct_order(customer_headers, product_id=4, farmer_id=1, payment_method="COD")["id"]
        for st in ["confirmed", "processing", "shipped"]:
            assert client.put(f"/api/farmer/orders/{ship_id}/status", headers=farmer_headers, json={"status": st}).status_code == 200
        assert client.post(f"/api/customer/orders/{ship_id}/cancel", headers=customer_headers).status_code == 400
        assert client.post(f"/api/admin/orders/{ship_id}/cancel", headers=admin_headers, json={"reason": "Too late"}).status_code == 400
        print(" -> Admin cancellation & Shipped cutoff: OK")

        # 8h. Legacy order fallback (itemsJson & 0 order_status_events) + dashboard zero count check
        db = SessionLocal()
        try:
            legacy_order = Order(
                orderNumber=f"ORD-LEGACY-{int(time.time())}",
                customerId=customer_data["user"]["id"],
                farmerId=1,
                totalAmount=160.0,
                status="shipped",
                deliveryAddress="Legacy Test Addr",
                paymentMethod="COD",
                paymentStatus="pending",
                itemsJson=json.dumps([{"productId": 4, "productName": "Organic Tomatoes", "quantity": 4, "price": 40, "total": 160}]),
            )
            db.add(legacy_order)
            db.commit()
            db.refresh(legacy_order)
            legacy_id = legacy_order.id
        finally:
            db.close()

        leg = client.get(f"/api/customer/orders/{legacy_id}", headers=customer_headers).json()["order"]
        assert len(leg["items"]) == 1 and leg["items"][0]["productName"] == "Organic Tomatoes"
        assert leg["timeline"][0]["timestamp"] is not None
        assert leg["timeline"][1]["timestamp"] is None and leg["timeline"][3]["state"] == "current"

        # Farmer #3 (new farmer with 0 orders) dashboard must return real '0' rather than hardcoded 5/72450
        r = client.post("/api/auth/login", json={"email": "dhanyadnya.farmer@agrismart.com", "password": "Farmer@123"})
        if r.status_code == 200:
            f3_headers = {"Authorization": f"Bearer {r.json()['token']}"}
            f3_dash = client.get("/api/farmer/dashboard", headers=f3_headers).json()["stats"]
            assert f3_dash["pendingOrders"] == "0", f"Expected real '0' pendingOrders, got {f3_dash['pendingOrders']}"

        r = client.get("/api/customer/orders?status=delivered", headers=customer_headers)
        assert r.status_code == 200 and all(o["status"] == "delivered" for o in r.json()["orders"])

        # 8i. Admin GMV calculation excludes cancelled/rejected, has no ₹84.2L fallback, and returns 0 on zero eligible orders
        db = SessionLocal()
        try:
            all_orders = db.query(Order).all()
            expected_gmv = round(
                sum(
                    float(o.totalAmount or 0.0)
                    for o in all_orders
                    if (o.status or "").lower() not in ("cancelled", "rejected")
                ),
                2,
            )
            has_cancelled = any((o.status or "").lower() == "cancelled" for o in all_orders)
            has_rejected = any((o.status or "").lower() == "rejected" for o in all_orders)
            assert has_cancelled and has_rejected and expected_gmv > 0
        finally:
            db.close()

        gmv_kpis = client.get("/api/admin/dashboard", headers=admin_headers).json()["kpis"]
        assert gmv_kpis["grossMerchandiseValue"] != "₹84.2L"
        assert round(float(gmv_kpis["grossMerchandiseValueRaw"]), 2) == expected_gmv

        db = SessionLocal()
        try:
            db.add_all([
                Order(
                    orderNumber=f"ORD-GMV-CAN-{int(time.time())}",
                    customerId=customer_data["user"]["id"],
                    farmerId=1,
                    totalAmount=500.0,
                    status="cancelled",
                    paymentMethod="COD",
                    paymentStatus="pending",
                ),
                Order(
                    orderNumber=f"ORD-GMV-REJ-{int(time.time())}",
                    customerId=customer_data["user"]["id"],
                    farmerId=1,
                    totalAmount=700.0,
                    status="rejected",
                    paymentMethod="COD",
                    paymentStatus="pending",
                ),
                Order(
                    orderNumber=f"ORD-GMV-ELG-{int(time.time())}",
                    customerId=customer_data["user"]["id"],
                    farmerId=1,
                    totalAmount=320.0,
                    status="delivered",
                    paymentMethod="COD",
                    paymentStatus="pending",
                ),
            ])
            db.commit()
        finally:
            db.close()

        gmv_after_kpis = client.get("/api/admin/dashboard", headers=admin_headers).json()["kpis"]
        assert round(float(gmv_after_kpis["grossMerchandiseValueRaw"]), 2) == round(expected_gmv + 320.0, 2)

        # Verify zero GMV when isolated agrismart_test has 0 orders or only cancelled/rejected orders
        assert_safe_test_database()
        db = SessionLocal()
        try:
            db.query(Payment).delete()
            db.query(Order).delete()
            db.commit()
        finally:
            db.close()

        empty_gmv_kpis = client.get("/api/admin/dashboard", headers=admin_headers).json()["kpis"]
        assert float(empty_gmv_kpis["grossMerchandiseValueRaw"]) == 0.0
        assert empty_gmv_kpis["grossMerchandiseValue"] == "₹0"

        db = SessionLocal()
        try:
            db.add_all([
                Order(
                    orderNumber=f"ORD-ZERO-CAN-{int(time.time())}",
                    customerId=customer_data["user"]["id"],
                    farmerId=1,
                    totalAmount=900.0,
                    status="cancelled",
                    paymentMethod="COD",
                    paymentStatus="pending",
                ),
                Order(
                    orderNumber=f"ORD-ZERO-REJ-{int(time.time())}",
                    customerId=customer_data["user"]["id"],
                    farmerId=1,
                    totalAmount=650.0,
                    status="rejected",
                    paymentMethod="COD",
                    paymentStatus="pending",
                ),
            ])
            db.commit()
        finally:
            db.close()

        only_terminated_kpis = client.get("/api/admin/dashboard", headers=admin_headers).json()["kpis"]
        assert float(only_terminated_kpis["grossMerchandiseValueRaw"]) == 0.0
        assert only_terminated_kpis["grossMerchandiseValue"] == "₹0"
        print(" -> Admin GMV excludes cancelled/rejected, no ₹84.2L fallback, returns 0 on empty: OK")

        # 8j. Server-side price & quantity integrity (directItem & cart checkout)
        tamper_res = client.post(
            "/api/customer/checkout",
            headers=customer_headers,
            json={
                "deliveryAddress": "Tamper Check Addr",
                "paymentMethod": "UPI",
                "directItem": {
                    "productId": 4,
                    "productName": "Forged Name",
                    "quantity": 2.0,
                    "price": 1.0,
                    "unitPrice": 0.01,
                    "subtotal": 1.0,
                    "farmerId": 2,
                },
            },
        )
        assert tamper_res.status_code == 201, f"Direct checkout with DB product failed: {tamper_res.text}"
        tamper_order = tamper_res.json()["order"]
        # DB productId=4 has pricePerKg=40.0, farmerId=1 -> 2 * 40.0 = 80.0
        assert float(tamper_order["totalAmount"]) == 80.0
        assert int(tamper_order["farmerId"]) == 1
        tamper_detail = client.get(f"/api/customer/orders/{tamper_order['id']}", headers=customer_headers).json()["order"]
        assert tamper_detail["items"][0]["unitPrice"] == 40.0 and tamper_detail["items"][0]["subtotal"] == 80.0

        # Invalid/zero/negative/excessive quantities and missing/unavailable product rejections
        for bad_qty in (0, -2):
            assert client.post("/api/customer/checkout", headers=customer_headers, json={"paymentMethod": "COD", "directItem": {"productId": 4, "quantity": bad_qty, "price": 40.0}}).status_code == 422
        assert client.post("/api/customer/checkout", headers=customer_headers, json={"paymentMethod": "COD", "directItem": {"productId": 4, "quantity": 999999.0}}).status_code == 400
        assert client.post("/api/customer/checkout", headers=customer_headers, json={"paymentMethod": "COD", "directItem": {"productId": 999999, "quantity": 1.0, "price": 10.0}}).status_code == 400

        # Stale/tampered CartItem.price in DB cannot lower cart checkout total
        client.post("/api/customer/cart", headers=customer_headers, json={"productId": 4, "quantity": 3.0})
        db = SessionLocal()
        try:
            ci = db.query(CartItem).filter(CartItem.userId == customer_data["user"]["id"], CartItem.productId == 4).first()
            ci.price = 0.01
            db.commit()
        finally:
            db.close()
        cart_tamper_res = client.post("/api/customer/checkout", headers=customer_headers, json={"paymentMethod": "COD"})
        assert cart_tamper_res.status_code == 201
        assert float(cart_tamper_res.json()["order"]["totalAmount"]) == 120.0  # 3 * 40.0

        # Unavailable product rejected
        db = SessionLocal()
        try:
            unavail_prod = Product(farmerId=1, categoryId=1, name="Off Season Crop", pricePerKg=50.0, availableQuantity=10.0, isAvailable=False)
            db.add(unavail_prod)
            db.commit()
            db.refresh(unavail_prod)
            unavail_pid = unavail_prod.id
        finally:
            db.close()
        assert client.post("/api/customer/checkout", headers=customer_headers, json={"paymentMethod": "COD", "directItem": {"productId": unavail_pid, "quantity": 1.0}}).status_code == 400
        print(" -> Server-side pricing, stock & quantity checks (direct & cart): OK")

        # 8k. Deleted product in cart + legacy mixed-farmer order isolation
        db = SessionLocal()
        try:
            temp_del_prod = Product(farmerId=2, categoryId=1, name="Deleted Soon", pricePerKg=55.0, availableQuantity=10.0, isAvailable=True)
            db.add(temp_del_prod)
            db.commit()
            db.refresh(temp_del_prod)
            orphan_ci = CartItem(userId=customer_data["user"]["id"], productId=temp_del_prod.id, quantity=2.0, price=55.0)
            db.add(orphan_ci)
            db.commit()
            db.refresh(orphan_ci)
            orphan_ci_id = orphan_ci.id
            # Simulate deleted product reference in legacy cart_items table (without cascade deletion)
            db.execute(text("SET FOREIGN_KEY_CHECKS=0"))
            db.execute(text("DELETE FROM `products` WHERE `id` = :pid"), {"pid": temp_del_prod.id})
            db.execute(text("SET FOREIGN_KEY_CHECKS=1"))
            db.commit()
        finally:
            db.close()

        cart_snapshot = client.get("/api/customer/cart", headers=customer_headers).json()
        missing_row = next(itm for itm in cart_snapshot["items"] if itm["id"] == orphan_ci_id)
        assert missing_row["farmerId"] is None, f"Must not assign fake farmerId=1 on deleted product: {missing_row}"
        assert missing_row["isMissing"] is True
        del_cart_checkout = client.post("/api/customer/checkout", headers=customer_headers, json={"paymentMethod": "COD"})
        assert del_cart_checkout.status_code == 400
        assert client.delete(f"/api/customer/cart/{orphan_ci_id}", headers=customer_headers).status_code == 200

        # Simulate legacy mixed-farmer order rows (both order_items & itemsJson-only) assigned to farmerId=1
        db = SessionLocal()
        try:
            mixed_legacy_1 = Order(
                orderNumber=f"ORD-MIXED-1-{int(time.time())}",
                customerId=customer_data["user"]["id"],
                farmerId=1,
                totalAmount=220.0,
                status="confirmed",
                paymentMethod="COD",
                paymentStatus="pending",
            )
            mixed_legacy_json = Order(
                orderNumber=f"ORD-MIXED-2-{int(time.time())}",
                customerId=customer_data["user"]["id"],
                farmerId=1,
                totalAmount=220.0,
                status="pending",
                paymentMethod="COD",
                paymentStatus="pending",
                itemsJson=json.dumps([
                    {"productId": 4, "productName": "Organic Tomatoes", "quantity": 4, "unitPrice": 40, "subtotal": 160},
                    {"productId": 7, "productName": "Groundnuts", "quantity": 1, "unitPrice": 60, "subtotal": 60},
                ]),
            )
            db.add_all([mixed_legacy_1, mixed_legacy_json])
            db.commit()
            db.refresh(mixed_legacy_1)
            db.refresh(mixed_legacy_json)
            db.add_all([
                OrderItem(orderId=mixed_legacy_1.id, productId=4, productName="Organic Tomatoes", quantity=4.0, unitPrice=40.0, subtotal=160.0),
                OrderItem(orderId=mixed_legacy_1.id, productId=7, productName="Groundnuts", quantity=1.0, unitPrice=60.0, subtotal=60.0),
            ])
            db.commit()
            m1_id, m2_id = mixed_legacy_1.id, mixed_legacy_json.id
        finally:
            db.close()

        f1_orders = client.get("/api/farmer/orders", headers=farmer_headers).json()["orders"]
        for oid in (m1_id, m2_id):
            row = next(o for o in f1_orders if o["id"] == oid)
            assert len(row["items"]) == 1
            assert row["items"][0]["productId"] == 4
            assert row["items"][0]["productName"] == "Organic Tomatoes"
            assert all(itm["productId"] != 7 and itm["productName"] != "Groundnuts" for itm in row["items"])
            assert float(row["totalAmount"]) == 160.0
        print(" -> Deleted cart product guard & legacy mixed-farmer item isolation: OK")

        print("\n==================================================")
        print(f"  ALL FASTAPI TESTS PASSED ON {settings.effective_db_name}!")
        print("==================================================")


if __name__ == "__main__":
    test_suite()
