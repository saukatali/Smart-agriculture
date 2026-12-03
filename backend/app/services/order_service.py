import json
import math
import time
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.models.cart import CartItem
from app.models.notification import Notification
from app.models.order import Order, OrderItem, OrderStatusEvent
from app.models.product import Product
from app.models.user import User
from app.schemas.order import OrderCreate
from app.services.payment_service import PaymentService

HAPPY_PATH_STAGES = ["pending", "confirmed", "processing", "shipped", "delivered"]
TERMINAL_STATUSES = {"delivered", "cancelled", "rejected"}
FORWARD_TRANSITIONS = {
    "pending": "confirmed",
    "confirmed": "processing",
    "processing": "shipped",
    "shipped": "delivered",
}
STAGE_METADATA = {
    "pending": ("Order Placed", "Your order has been received and awaits farmer confirmation."),
    "confirmed": ("Order Confirmed", "The farmer accepted your order for preparation."),
    "processing": ("Processing Produce", "Your produce is being harvested, sorted, and packed."),
    "shipped": ("Shipped", "Your order is on the way to your delivery address."),
    "delivered": ("Delivered", "Your order has been delivered."),
    "cancelled": ("Order Cancelled", "This order was cancelled before dispatch."),
    "rejected": ("Order Rejected", "The farmer could not fulfill this order."),
}


class OrderService:
    @staticmethod
    def _parse_product_id(raw_pid: object) -> Optional[int]:
        if isinstance(raw_pid, bool) or raw_pid is None:
            return None
        if isinstance(raw_pid, int):
            return raw_pid if raw_pid > 0 else None
        if isinstance(raw_pid, str) and raw_pid.strip().isdigit():
            parsed = int(raw_pid.strip())
            return parsed if parsed > 0 else None
        return None

    @staticmethod
    def _parse_positive_quantity(raw_qty: object, field_name: str = "Quantity") -> float:
        if isinstance(raw_qty, bool) or raw_qty is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{field_name} must be a positive number.",
            )
        try:
            qty = float(raw_qty)
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{field_name} must be a valid number.",
            )
        if math.isnan(qty) or math.isinf(qty) or qty <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{field_name} must be greater than 0.",
            )
        return qty

    @staticmethod
    def _validate_and_price_order_item(
        db: Session,
        raw_product_id: object,
        raw_quantity: object,
        product_cache: Optional[dict[int, Product]] = None,
    ) -> dict:
        """
        Resolves a checkout item strictly from the database Product row (`pricePerKg`,
        `isAvailable`, `availableQuantity`, `farmerId`) and rejects missing products,
        unavailable listings, invalid quantities, or out-of-stock quantities.
        """
        pid = OrderService._parse_product_id(raw_product_id)
        if pid is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Each order item must specify a valid existing productId.",
            )
        qty = OrderService._parse_positive_quantity(raw_quantity, "Order quantity")

        if product_cache is not None and pid in product_cache:
            prod = product_cache[pid]
        else:
            prod = db.query(Product).filter(Product.id == pid).with_for_update().first()
            if prod is not None and product_cache is not None:
                product_cache[pid] = prod

        if not prod:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Product (ID {pid}) no longer exists and cannot be ordered.",
            )
        if not bool(prod.isAvailable):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Product '{prod.name}' is currently unavailable.",
            )

        available_qty = float(prod.availableQuantity or 0.0)
        if available_qty <= 0 or qty > available_qty:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient stock for '{prod.name}': requested {qty}, available {available_qty}.",
            )

        unit_price = round(float(prod.pricePerKg), 2)
        if math.isnan(unit_price) or math.isinf(unit_price) or unit_price < 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid server price configuration for product '{prod.name}'.",
            )
        subtotal = round(qty * unit_price, 2)

        return {
            "productId": prod.id,
            "productName": prod.name,
            "quantity": qty,
            "unit": prod.unit or "kg",
            "unitPrice": unit_price,
            "price": unit_price,
            "subtotal": subtotal,
            "primaryImage": prod.primaryImage or "grain",
            "farmerId": prod.farmerId,
            "availableQuantity": available_qty,
        }

    @staticmethod
    def get_cart(db: Session, user_id: int) -> dict:
        items = db.query(CartItem).filter(CartItem.userId == user_id).order_by(CartItem.id.desc()).all()
        formatted_items = []
        total = 0.0
        has_unavailable = False

        for ci in items:
            prod = db.query(Product).filter(Product.id == ci.productId).first()
            if not prod:
                has_unavailable = True
                formatted_items.append({
                    "id": ci.id,
                    "userId": ci.userId,
                    "productId": ci.productId,
                    "quantity": ci.quantity,
                    "price": 0.0,
                    "productName": "Unavailable Product",
                    "unit": "kg",
                    "primaryImage": "grain",
                    "location": None,
                    "farmerId": None,
                    "farmerName": "Unavailable",
                    "isMissing": True,
                    "isAvailable": False,
                    "createdAt": str(ci.createdAt) if ci.createdAt else None,
                })
                continue

            farmer_user = db.query(User).filter(User.id == prod.farmerId).first()
            price = round(float(prod.pricePerKg), 2)
            sub = round(price * ci.quantity, 2)
            total += sub
            if not bool(prod.isAvailable) or float(prod.availableQuantity or 0.0) < ci.quantity:
                has_unavailable = True

            formatted_items.append({
                "id": ci.id,
                "userId": ci.userId,
                "productId": ci.productId,
                "quantity": ci.quantity,
                "price": price,
                "productName": prod.name,
                "unit": prod.unit or "kg",
                "primaryImage": prod.primaryImage or "grain",
                "location": prod.location or "Ahmedabad",
                "farmerId": prod.farmerId,
                "farmerName": farmer_user.name if farmer_user else "Local Farmer",
                "isMissing": False,
                "isAvailable": bool(prod.isAvailable),
                "createdAt": str(ci.createdAt) if ci.createdAt else None,
            })

        return {
            "success": True,
            "count": len(formatted_items),
            "items": formatted_items,
            "totalAmount": round(total, 2),
            "hasUnavailableItems": has_unavailable,
        }

    @staticmethod
    def add_to_cart(db: Session, user_id: int, product_id: int, quantity: float = 1.0) -> dict:
        qty = OrderService._parse_positive_quantity(quantity, "Cart quantity")
        prod = db.query(Product).filter(Product.id == product_id).first()
        if not prod:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
        if not bool(prod.isAvailable):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Product '{prod.name}' is currently unavailable.",
            )

        existing = db.query(CartItem).filter(
            CartItem.userId == user_id,
            CartItem.productId == product_id,
        ).first()

        new_qty = (existing.quantity if existing else 0.0) + qty
        available_qty = float(prod.availableQuantity or 0.0)
        if available_qty <= 0 or new_qty > available_qty:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient stock for '{prod.name}': requested {new_qty}, available {available_qty}.",
            )

        server_price = round(float(prod.pricePerKg), 2)
        if existing:
            existing.quantity = new_qty
            existing.price = server_price
            db.commit()
            db.refresh(existing)
        else:
            new_item = CartItem(
                userId=user_id,
                productId=product_id,
                quantity=qty,
                price=server_price,
            )
            db.add(new_item)
            db.commit()

        return OrderService.get_cart(db, user_id)

    @staticmethod
    def update_cart_item(db: Session, user_id: int, item_id: int, quantity: float) -> dict:
        item = db.query(CartItem).filter(CartItem.id == item_id, CartItem.userId == user_id).first()
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found")

        if isinstance(quantity, bool) or math.isnan(float(quantity)) or math.isinf(float(quantity)):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Quantity must be a valid number.")

        if quantity <= 0:
            db.delete(item)
        else:
            prod = db.query(Product).filter(Product.id == item.productId).first()
            if not prod:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Product (ID {item.productId}) no longer exists and cannot be updated.",
                )
            if not bool(prod.isAvailable):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Product '{prod.name}' is currently unavailable.",
                )
            available_qty = float(prod.availableQuantity or 0.0)
            if quantity > available_qty:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Insufficient stock for '{prod.name}': requested {quantity}, available {available_qty}.",
                )
            item.quantity = float(quantity)
            item.price = round(float(prod.pricePerKg), 2)
        db.commit()

        return OrderService.get_cart(db, user_id)

    @staticmethod
    def remove_from_cart(db: Session, user_id: int, item_id: int) -> dict:
        item = db.query(CartItem).filter(CartItem.id == item_id, CartItem.userId == user_id).first()
        if item:
            db.delete(item)
            db.commit()
        return OrderService.get_cart(db, user_id)

    @staticmethod
    def clear_cart(db: Session, user_id: int) -> bool:
        db.query(CartItem).filter(CartItem.userId == user_id).delete()
        db.commit()
        return True

    @staticmethod
    def _record_status_event(
        db: Session,
        order_id: int,
        status_val: str,
        actor_user: Optional[User] = None,
        note: Optional[str] = None,
    ) -> OrderStatusEvent:
        event = OrderStatusEvent(
            orderId=order_id,
            status=status_val.lower(),
            actorUserId=actor_user.id if actor_user else None,
            actorRole=actor_user.role if actor_user else "system",
            note=note,
        )
        db.add(event)
        return event

    @staticmethod
    def create_order(db: Session, customer_id: int, data: OrderCreate) -> dict:
        order_number = f"ORD-{int(time.time()) % 1000000:06d}-{int(time.time() * 1000) % 900 + 100}"
        items_payload: list[dict] = []
        product_cache: dict[int, Product] = {}
        is_direct = data.directItem is not None

        if is_direct:
            validated = OrderService._validate_and_price_order_item(
                db,
                data.directItem.get("productId"),
                data.directItem.get("quantity"),
                product_cache=product_cache,
            )
            items_payload = [validated]
        else:
            cart_rows = (
                db.query(CartItem)
                .filter(CartItem.userId == customer_id)
                .order_by(CartItem.productId.asc(), CartItem.id.asc())
                .all()
            )
            if not cart_rows:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Your cart is empty.")

            qty_by_pid: dict[int, float] = {}
            for ci in cart_rows:
                validated = OrderService._validate_and_price_order_item(
                    db,
                    ci.productId,
                    ci.quantity,
                    product_cache=product_cache,
                )
                pid = validated["productId"]
                qty_by_pid[pid] = qty_by_pid.get(pid, 0.0) + validated["quantity"]
                if qty_by_pid[pid] > validated["availableQuantity"]:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Insufficient stock for '{validated['productName']}': "
                            f"requested {qty_by_pid[pid]}, available {validated['availableQuantity']}."
                        ),
                    )
                items_payload.append(validated)

        farmer_ids = {
            int(itm["farmerId"])
            for itm in items_payload
            if itm.get("farmerId") is not None
        }
        if len(farmer_ids) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mixed-farmer carts cannot be checked out in a single order. Please place separate orders per farmer.",
            )
        if not farmer_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unable to resolve a valid farmer for checkout items.",
            )

        farmer_id = next(iter(farmer_ids))
        total_amount = round(sum(float(itm["subtotal"]) for itm in items_payload), 2)
        sanitized_snapshot = [
            {
                "productId": itm["productId"],
                "productName": itm["productName"],
                "quantity": itm["quantity"],
                "unit": itm["unit"],
                "unitPrice": itm["unitPrice"],
                "subtotal": itm["subtotal"],
                "primaryImage": itm["primaryImage"],
                "farmerId": itm["farmerId"],
            }
            for itm in items_payload
        ]

        method_upper = (data.paymentMethod or "COD").strip().upper()

        new_order = Order(
            orderNumber=order_number,
            customerId=customer_id,
            farmerId=farmer_id,
            totalAmount=total_amount,
            status="pending",
            deliveryAddress=data.deliveryAddress,
            paymentMethod=method_upper,
            paymentStatus="pending",
            itemsJson=json.dumps(sanitized_snapshot, default=str),
            customerName=data.customerName,
            customerMobile=data.customerMobile,
        )
        db.add(new_order)
        db.commit()
        db.refresh(new_order)

        for itm in items_payload:
            order_item = OrderItem(
                orderId=new_order.id,
                productId=itm["productId"],
                productName=itm["productName"],
                quantity=itm["quantity"],
                unitPrice=itm["unitPrice"],
                subtotal=itm["subtotal"],
            )
            db.add(order_item)

        OrderService._record_status_event(
            db,
            order_id=new_order.id,
            status_val="pending",
            actor_user=db.query(User).filter(User.id == customer_id).first(),
            note="Order placed by customer",
        )

        notif = Notification(
            userId=farmer_id,
            title="New Order Received!",
            message=f"Order {order_number} for ₹{total_amount:.0f} is awaiting your confirmation.",
            type="order",
            isRead=False,
        )
        db.add(notif)
        db.commit()

        if not is_direct:
            OrderService.clear_cart(db, customer_id)

        return {
            "success": True,
            "message": "Order placed successfully into MySQL!",
            "order": {
                "id": new_order.id,
                "orderNumber": new_order.orderNumber,
                "customerId": new_order.customerId,
                "farmerId": new_order.farmerId,
                "totalAmount": new_order.totalAmount,
                "status": new_order.status,
                "deliveryAddress": new_order.deliveryAddress,
                "paymentMethod": new_order.paymentMethod,
                "paymentStatus": new_order.paymentStatus,
                "createdAt": new_order.createdAt,
            },
        }

    @staticmethod
    def _serialize_order_items(
        db: Session,
        order: Order,
        product_cache: Optional[dict[int, Optional[Product]]] = None,
        restrict_farmer_id: Optional[int] = None,
    ) -> tuple[list[dict], bool]:
        cache = product_cache if product_cache is not None else {}

        def _get_product(pid: Optional[int]) -> Optional[Product]:
            if pid is None:
                return None
            if pid not in cache:
                cache[pid] = db.query(Product).filter(Product.id == pid).first()
            return cache[pid]

        raw_entries: list[dict] = []
        if order.items:
            for item in order.items:
                raw_entries.append({
                    "id": item.id,
                    "productId": OrderService._parse_product_id(item.productId),
                    "productName": item.productName,
                    "quantity": float(item.quantity or 0.0),
                    "unitPrice": float(item.unitPrice or 0.0),
                    "subtotal": float(item.subtotal or 0.0),
                    "unit": None,
                    "primaryImage": None,
                })
        elif order.itemsJson:
            # Legacy fallback for seeded orders populated via `itemsJson` without `order_items` rows
            try:
                parsed = json.loads(order.itemsJson)
                if isinstance(parsed, list):
                    for idx, raw in enumerate(parsed):
                        if not isinstance(raw, dict):
                            continue
                        qty = float(raw.get("quantity") or 1.0)
                        unit_price = float(raw.get("unitPrice") or raw.get("price") or 0.0)
                        subtotal = float(raw.get("subtotal") or raw.get("total") or (qty * unit_price))
                        raw_entries.append({
                            "id": int(raw.get("id") or (idx + 1)),
                            "productId": OrderService._parse_product_id(raw.get("productId")),
                            "productName": str(raw.get("productName") or raw.get("name") or "Produce"),
                            "quantity": qty,
                            "unitPrice": unit_price,
                            "subtotal": subtotal,
                            "unit": raw.get("unit"),
                            "primaryImage": raw.get("primaryImage"),
                        })
            except Exception:
                pass

        serialized: list[dict] = []
        excluded_any = False
        for entry in raw_entries:
            prod = _get_product(entry["productId"])
            if restrict_farmer_id is not None:
                # Strict farmer item isolation: never expose foreign or unverified deleted-product items
                if prod is None or prod.farmerId != restrict_farmer_id:
                    excluded_any = True
                    continue
            serialized.append({
                "id": entry["id"],
                "productId": entry["productId"],
                "productName": entry["productName"],
                "quantity": entry["quantity"],
                "unit": str(entry["unit"] or (prod.unit if prod else "kg")),
                "unitPrice": entry["unitPrice"],
                "subtotal": entry["subtotal"],
                "primaryImage": entry["primaryImage"] or (prod.primaryImage if prod else "grain"),
            })
        return serialized, excluded_any

    @staticmethod
    def build_order_timeline(order: Order) -> list[dict]:
        current_status = (order.status or "pending").lower()
        events = list(order.status_events or [])
        event_by_status: dict[str, OrderStatusEvent] = {}
        for ev in events:
            key = (ev.status or "").lower()
            if key and key not in event_by_status:
                event_by_status[key] = ev

        timeline: list[dict] = []

        if current_status in ("cancelled", "rejected"):
            pending_ev = event_by_status.get("pending")
            pending_label, pending_desc = STAGE_METADATA["pending"]
            timeline.append({
                "status": "pending",
                "label": pending_label,
                "description": pending_desc,
                "state": "completed",
                "timestamp": pending_ev.createdAt if pending_ev else order.createdAt,
                "note": pending_ev.note if pending_ev else None,
            })
            for intermediate in ("confirmed", "processing"):
                ev = event_by_status.get(intermediate)
                if ev:
                    lbl, desc = STAGE_METADATA[intermediate]
                    timeline.append({
                        "status": intermediate,
                        "label": lbl,
                        "description": desc,
                        "state": "completed",
                        "timestamp": ev.createdAt,
                        "note": ev.note,
                    })

            term_ev = event_by_status.get(current_status)
            term_label, term_desc = STAGE_METADATA[current_status]
            term_note = order.cancellationReason or (term_ev.note if term_ev else None)
            timeline.append({
                "status": current_status,
                "label": term_label,
                "description": term_desc,
                "state": "terminated",
                "timestamp": term_ev.createdAt if term_ev else (order.updatedAt or order.createdAt),
                "note": term_note,
            })
            return timeline

        cur_idx = HAPPY_PATH_STAGES.index(current_status) if current_status in HAPPY_PATH_STAGES else 0
        for idx, stage in enumerate(HAPPY_PATH_STAGES):
            ev = event_by_status.get(stage)
            label, description = STAGE_METADATA[stage]
            if idx < cur_idx:
                state = "completed"
                ts = ev.createdAt if ev else (order.createdAt if stage == "pending" else None)
            elif idx == cur_idx:
                state = "completed" if current_status == "delivered" else "current"
                ts = ev.createdAt if ev else (order.createdAt if stage == "pending" else order.updatedAt)
            else:
                state = "upcoming"
                ts = None

            timeline.append({
                "status": stage,
                "label": label,
                "description": description,
                "state": state,
                "timestamp": ts,
                "note": ev.note if ev else None,
            })

        return timeline

    @staticmethod
    def _serialize_customer_order(
        db: Session,
        order: Order,
        include_timeline: bool = True,
        product_cache: Optional[dict[int, Optional[Product]]] = None,
        farmer_cache: Optional[dict[int, str]] = None,
    ) -> dict:
        f_cache = farmer_cache if farmer_cache is not None else {}
        farmer_name = "AgriSmart Farmer"
        if order.farmerId:
            if order.farmerId not in f_cache:
                farmer_user = db.query(User).filter(User.id == order.farmerId).first()
                f_cache[order.farmerId] = farmer_user.name if farmer_user else "AgriSmart Farmer"
            farmer_name = f_cache[order.farmerId]

        return {
            "id": order.id,
            "orderNumber": order.orderNumber,
            "customerId": order.customerId,
            "farmerId": order.farmerId,
            "farmerName": farmer_name,
            "totalAmount": float(order.totalAmount or 0.0),
            "status": (order.status or "pending").lower(),
            "deliveryAddress": order.deliveryAddress,
            "paymentMethod": order.paymentMethod or "COD",
            "paymentStatus": (order.paymentStatus or "pending").lower(),
            "cancellationReason": order.cancellationReason,
            "customerName": order.customerName,
            "customerMobile": order.customerMobile,
            "createdAt": order.createdAt,
            "updatedAt": order.updatedAt,
            "items": OrderService._serialize_order_items(db, order, product_cache=product_cache)[0],
            "timeline": OrderService.build_order_timeline(order) if include_timeline else [],
        }

    @staticmethod
    def get_farmer_orders(db: Session, farmer_id: int) -> list[dict]:
        orders = (
            db.query(Order)
            .options(selectinload(Order.items))
            .filter(Order.farmerId == farmer_id)
            .order_by(Order.id.desc())
            .all()
        )
        product_cache: dict[int, Optional[Product]] = {}
        results: list[dict] = []
        for o in orders:
            visible_items, excluded_any = OrderService._serialize_order_items(
                db,
                o,
                product_cache=product_cache,
                restrict_farmer_id=farmer_id,
            )
            scoped_total = (
                round(sum(float(itm["subtotal"]) for itm in visible_items), 2)
                if excluded_any
                else o.totalAmount
            )
            results.append({
                "id": o.id,
                "orderNumber": o.orderNumber,
                "customerId": o.customerId,
                "farmerId": o.farmerId,
                "customerName": o.customerName or "Customer",
                "customerMobile": o.customerMobile,
                "totalAmount": scoped_total,
                "status": (o.status or "pending").lower(),
                "deliveryAddress": o.deliveryAddress,
                "paymentMethod": o.paymentMethod or "COD",
                "paymentStatus": (o.paymentStatus or "pending").lower(),
                "cancellationReason": o.cancellationReason,
                "createdAt": o.createdAt,
                "updatedAt": o.updatedAt,
                "items": visible_items,
            })
        return results

    @staticmethod
    def get_all_orders_enriched(db: Session, limit: int = 50) -> list[dict]:
        orders = (
            db.query(Order)
            .options(selectinload(Order.items))
            .order_by(Order.id.desc())
            .limit(limit)
            .all()
        )
        product_cache: dict[int, Optional[Product]] = {}
        farmer_cache: dict[int, str] = {}
        return [
            OrderService._serialize_customer_order(
                db,
                o,
                include_timeline=False,
                product_cache=product_cache,
                farmer_cache=farmer_cache,
            )
            for o in orders
        ]

    @staticmethod
    def get_customer_orders(
        db: Session,
        customer_id: int,
        status_filter: Optional[str] = None,
    ) -> list[dict]:
        query = db.query(Order).filter(Order.customerId == customer_id)
        cleaned_filter = (status_filter or "").strip().lower()
        if cleaned_filter and cleaned_filter != "all":
            if cleaned_filter == "active":
                query = query.filter(Order.status.in_(["pending", "confirmed", "processing", "shipped"]))
            elif cleaned_filter in ("cancelled_rejected", "terminated"):
                query = query.filter(Order.status.in_(["cancelled", "rejected"]))
            else:
                query = query.filter(Order.status == cleaned_filter)

        orders = (
            query.options(selectinload(Order.items), selectinload(Order.status_events))
            .order_by(Order.id.desc())
            .all()
        )
        product_cache: dict[int, Optional[Product]] = {}
        farmer_cache: dict[int, str] = {}
        return [
            OrderService._serialize_customer_order(
                db,
                o,
                include_timeline=True,
                product_cache=product_cache,
                farmer_cache=farmer_cache,
            )
            for o in orders
        ]

    @staticmethod
    def get_customer_order_detail(db: Session, customer_id: int, order_id: int) -> dict:
        order = (
            db.query(Order)
            .options(selectinload(Order.items), selectinload(Order.status_events))
            .filter(Order.id == order_id)
            .first()
        )
        if not order:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
        if order.customerId != customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: You do not have permission to view this order.",
            )
        return OrderService._serialize_customer_order(db, order, include_timeline=True)

    @staticmethod
    def update_order_status(
        db: Session,
        order_id: int,
        new_status: str,
        actor_user: Optional[User] = None,
        reason: Optional[str] = None,
        allow_admin_cancel: bool = False,
        require_customer_actor: bool = False,
    ) -> dict:
        if actor_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authenticated actor is required for order status updates.",
            )

        actor_role = (actor_user.role or "").strip().lower()
        if actor_role not in ("customer", "farmer", "admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Unsupported user role.",
            )

        if require_customer_actor and actor_role != "customer":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Only customer accounts may cancel orders via the customer endpoint.",
            )

        order = db.query(Order).filter(Order.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

        current_status = (order.status or "pending").lower()
        target_status = (new_status or "").strip().lower()

        # Explicit customer-endpoint ownership check (defense in depth)
        if require_customer_actor and order.customerId != actor_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: You can only cancel your own orders.",
            )

        # Ownership enforcement (unassigned farmerId=None orders reject farmer mutations)
        if actor_role == "farmer":
            if order.farmerId is None or order.farmerId != actor_user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Forbidden: You can only manage orders assigned to your farm.",
                )
        elif actor_role == "customer":
            if order.customerId != actor_user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Forbidden: You can only manage your own orders.",
                )

        if actor_role == "admin" and not (allow_admin_cancel and target_status == "cancelled"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Admins may only cancel orders via authorized admin cancellation routes.",
            )

        if current_status in TERMINAL_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Order is already '{current_status}' and cannot transition to '{target_status}'.",
            )

        if target_status == current_status:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Order is already in '{current_status}' status.",
            )

        cleaned_reason = reason.strip() if reason and reason.strip() else None

        if target_status in ("cancelled", "rejected"):
            if current_status in ("shipped", "delivered"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Orders in '{current_status}' status cannot be cancelled or rejected.",
                )
            if target_status == "rejected":
                if actor_role != "farmer":
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Forbidden: Only the assigned farmer may reject an order.",
                    )
                if current_status != "pending":
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Only pending orders can be rejected.",
                    )
            else:  # target_status == "cancelled"
                if actor_role == "customer":
                    if current_status != "pending":
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Once confirmed, orders cannot be cancelled directly by customer.",
                        )
                elif actor_role == "farmer":
                    if current_status != "pending":
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Farmers can cancel only pending orders.",
                        )
                elif actor_role == "admin":
                    if current_status not in ("pending", "confirmed", "processing"):
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Admins cannot cancel orders in '{current_status}' status.",
                        )
                    if not cleaned_reason or len(cleaned_reason) < 3:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Admin cancellation requires a reason of at least 3 non-whitespace characters.",
                        )
        else:
            if actor_role != "farmer":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Forbidden: Only the assigned farmer can advance fulfillment statuses.",
                )
            expected_next = FORWARD_TRANSITIONS.get(current_status)
            if expected_next != target_status:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Invalid order transition from '{current_status}' to '{target_status}'. "
                        f"Expected next stage: '{expected_next}'."
                    ),
                )

        order.status = target_status
        refund_initiated = False
        if target_status in ("cancelled", "rejected"):
            if cleaned_reason:
                order.cancellationReason = cleaned_reason
            refund_initiated = PaymentService.mark_refund_pending(db, order)

        event_note = cleaned_reason or STAGE_METADATA.get(target_status, ("", ""))[1]
        OrderService._record_status_event(
            db,
            order_id=order.id,
            status_val=target_status,
            actor_user=actor_user,
            note=event_note,
        )

        # Notify affected counterparty
        if actor_role == "customer" and target_status == "cancelled" and order.farmerId:
            notif = Notification(
                userId=order.farmerId,
                title=f"Order {order.orderNumber} Cancelled",
                message="Customer cancelled this pending order.",
                type="order",
                isRead=False,
            )
            db.add(notif)
        else:
            refund_msg = " Payment refund is now pending provider confirmation." if refund_initiated else ""
            reason_msg = f" Reason: {cleaned_reason}." if cleaned_reason else ""
            notif = Notification(
                userId=order.customerId,
                title=f"Order {order.orderNumber} {target_status.upper()}",
                message=f"Your order status has been updated to {target_status}.{reason_msg}{refund_msg}",
                type="order",
                isRead=False,
            )
            db.add(notif)

        db.commit()
        db.refresh(order)

        return {
            "success": True,
            "message": f"Order status updated to {target_status}",
            "order": OrderService._serialize_customer_order(db, order, include_timeline=True),
        }

    @staticmethod
    def cancel_order_by_customer(
        db: Session,
        customer_user: User,
        order_id: int,
        reason: Optional[str] = None,
    ) -> dict:
        if customer_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required to cancel your order.",
            )
        if (customer_user.role or "").strip().lower() != "customer":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Only customer accounts may cancel orders via the customer endpoint.",
            )
        return OrderService.update_order_status(
            db,
            order_id=order_id,
            new_status="cancelled",
            actor_user=customer_user,
            reason=reason,
            require_customer_actor=True,
        )

    @staticmethod
    def cancel_order_by_admin(
        db: Session,
        admin_user: User,
        order_id: int,
        reason: str,
    ) -> dict:
        return OrderService.update_order_status(
            db,
            order_id=order_id,
            new_status="cancelled",
            actor_user=admin_user,
            reason=reason,
            allow_admin_cancel=True,
        )
