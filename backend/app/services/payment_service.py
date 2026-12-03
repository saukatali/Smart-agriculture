from datetime import datetime
from typing import Optional
from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.notification import Notification
from app.models.order import Order
from app.models.payment import Payment
from app.models.user import User


class PaymentService:
    @staticmethod
    def record_payment(
        db: Session,
        order_id: int,
        amount: float,
        method: str = "COD",
        actor_user: Optional[User] = None,
    ) -> Payment:
        """
        Records a client payment intent strictly in `'pending'` status.
        Never marks `Order.paymentStatus` as `'paid'`; actual payment completion
        requires a verified payment-provider capture webhook.
        """
        order = db.query(Order).filter(Order.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

        if actor_user:
            role = (actor_user.role or "").strip().lower()
            if role != "admin" and order.customerId != actor_user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Forbidden: You can only record payments for your own orders.",
                )

        if (order.paymentStatus or "").strip().lower() in ("paid", "completed", "refund_pending", "refunded"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payment for this order has already been captured or settled.",
            )

        expected_paise = round(float(order.totalAmount or 0.0) * 100)
        provided_paise = round(float(amount or 0.0) * 100)
        if provided_paise <= 0 or abs(provided_paise - expected_paise) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Payment amount must match the order total.",
            )

        method_upper = (method or "COD").strip().upper()

        existing_pending = (
            db.query(Payment)
            .filter(Payment.orderId == order_id, Payment.status == "pending")
            .order_by(Payment.id.desc())
            .first()
        )
        if existing_pending:
            existing_pending.amount = amount
            existing_pending.method = method_upper
            payment = existing_pending
        else:
            payment = Payment(
                orderId=order_id,
                amount=amount,
                currency="INR",
                status="pending",
                method=method_upper,
            )
            db.add(payment)

        db.commit()
        db.refresh(payment)
        return payment

    @staticmethod
    def apply_verified_capture_webhook(
        db: Session,
        order_id: int,
        provider_payment_id: str,
        amount: float,
        currency: str = "INR",
        provider_status: str = "captured",
        razorpay_order_id: Optional[str] = None,
        verified_signature: Optional[str] = None,
    ) -> dict:
        """
        Transitions `Order.paymentStatus` to `'paid'` ONLY after cryptographic
        provider webhook signature, amount, currency, status, and idempotency checks.
        """
        cleaned_payment_id = (provider_payment_id or "").strip()
        if len(cleaned_payment_id) < 3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Valid provider payment ID is required.",
            )

        order = db.query(Order).filter(Order.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

        if (order.status or "").strip().lower() in ("cancelled", "rejected"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot capture payment for an order in '{order.status}' status.",
            )

        existing_pid = db.query(Payment).filter(Payment.paymentId == cleaned_payment_id).first()
        if existing_pid:
            if existing_pid.orderId != order_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Payment ID '{cleaned_payment_id}' is already associated with another order.",
                )
            if (existing_pid.status or "").strip().lower() in ("paid", "completed", "refund_pending", "refunded"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Duplicate webhook: payment ID '{cleaned_payment_id}' already captured.",
                )

        if (order.paymentStatus or "").strip().lower() in ("paid", "completed", "refund_pending", "refunded"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate webhook: order paymentStatus is already '{order.paymentStatus}'.",
            )

        if (currency or "").strip().upper() != "INR":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported currency '{currency}'. Expected 'INR'.",
            )

        expected_paise = round(float(order.totalAmount or 0.0) * 100)
        received_paise = round(float(amount or 0.0) * 100)
        if received_paise <= 0 or abs(received_paise - expected_paise) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payment amount mismatch: expected ₹{order.totalAmount:.2f}, received ₹{amount:.2f}.",
            )

        normalized_status = (provider_status or "").strip().lower()
        existing_row = (
            existing_pid
            or db.query(Payment)
            .filter(Payment.orderId == order_id)
            .order_by(Payment.id.desc())
            .first()
        )

        if normalized_status == "failed":
            order.paymentStatus = "failed"
            if existing_row:
                existing_row.paymentId = cleaned_payment_id
                existing_row.amount = amount
                existing_row.status = "failed"
                existing_row.razorpayOrderId = razorpay_order_id
                existing_row.signature = verified_signature
                payment = existing_row
            else:
                payment = Payment(
                    orderId=order_id,
                    paymentId=cleaned_payment_id,
                    amount=amount,
                    currency="INR",
                    status="failed",
                    method=order.paymentMethod or "UPI",
                    razorpayOrderId=razorpay_order_id,
                    signature=verified_signature,
                )
                db.add(payment)
            db.commit()
            db.refresh(order)
            db.refresh(payment)
            return {
                "success": False,
                "message": "Payment failure recorded from provider webhook.",
                "order": {
                    "id": order.id,
                    "orderNumber": order.orderNumber,
                    "status": order.status,
                    "paymentStatus": order.paymentStatus,
                },
                "payment": {
                    "id": payment.id,
                    "orderId": payment.orderId,
                    "paymentId": payment.paymentId,
                    "status": payment.status,
                },
            }

        if normalized_status not in ("captured", "paid", "succeeded"):
            return {
                "success": False,
                "message": f"Webhook status '{provider_status}' keeps paymentStatus='{order.paymentStatus}'.",
                "order": {
                    "id": order.id,
                    "orderNumber": order.orderNumber,
                    "status": order.status,
                    "paymentStatus": order.paymentStatus,
                },
            }

        order.paymentStatus = "paid"
        if existing_row:
            existing_row.paymentId = cleaned_payment_id
            existing_row.amount = amount
            existing_row.currency = "INR"
            existing_row.status = "paid"
            existing_row.method = order.paymentMethod or existing_row.method or "UPI"
            existing_row.razorpayOrderId = razorpay_order_id
            existing_row.signature = verified_signature
            payment = existing_row
        else:
            payment = Payment(
                orderId=order.id,
                paymentId=cleaned_payment_id,
                amount=amount,
                currency="INR",
                status="paid",
                method=order.paymentMethod or "UPI",
                razorpayOrderId=razorpay_order_id,
                signature=verified_signature,
            )
            db.add(payment)

        notif = Notification(
            userId=order.customerId,
            title=f"Payment Confirmed for {order.orderNumber}",
            message=f"Payment of ₹{amount:.0f} was verified and captured (Ref: {cleaned_payment_id}).",
            type="payment",
            isRead=False,
        )
        db.add(notif)
        db.commit()
        db.refresh(order)
        db.refresh(payment)

        return {
            "success": True,
            "message": "Payment captured and verified via provider webhook.",
            "order": {
                "id": order.id,
                "orderNumber": order.orderNumber,
                "status": order.status,
                "paymentStatus": order.paymentStatus,
            },
            "payment": {
                "id": payment.id,
                "orderId": payment.orderId,
                "paymentId": payment.paymentId,
                "amount": payment.amount,
                "status": payment.status,
                "method": payment.method,
            },
        }

    @staticmethod
    def mark_refund_pending(db: Session, order: Order) -> bool:
        """
        Transitions a collected (`paid`/`completed`) order to `refund_pending` without
        prematurely marking it `refunded`. Unpaid COD or uncaptured UPI (`pending`) orders stay unchanged.
        """
        if (order.paymentStatus or "").strip().lower() not in ("paid", "completed"):
            return False

        order.paymentStatus = "refund_pending"
        payments = db.query(Payment).filter(Payment.orderId == order.id).all()
        for payment in payments:
            if (payment.status or "").strip().lower() in ("paid", "completed"):
                payment.status = "refund_pending"
        return True

    @staticmethod
    def _ensure_unique_refund_id(db: Session, order_id: int, cleaned_refund_id: str) -> None:
        duplicate = (
            db.query(Payment)
            .filter(
                or_(
                    Payment.refundId == cleaned_refund_id,
                    Payment.paymentId == cleaned_refund_id,
                ),
                Payment.orderId != order_id,
            )
            .first()
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Refund reference ID '{cleaned_refund_id}' is already linked to another order.",
            )

    @staticmethod
    def confirm_refund(
        db: Session,
        order_id: int,
        provider_refund_id: str,
        note: Optional[str] = None,
        actor_user: Optional[User] = None,
    ) -> JSONResponse:
        """
        Logs an admin-submitted refund reference for auditability and uniqueness,
        but NEVER marks `Order.paymentStatus` as `'refunded'` without verified payment
        provider gateway confirmation or an authenticated provider webhook.
        """
        cleaned_refund_id = (provider_refund_id or "").strip()
        if len(cleaned_refund_id) < 3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Valid payment provider refund ID is required (at least 3 characters).",
            )

        order = db.query(Order).filter(Order.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order not found",
            )

        if (order.paymentStatus or "").strip().lower() != "refund_pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot process refund when paymentStatus is '{order.paymentStatus}'. "
                    "Order must be in 'refund_pending' status."
                ),
            )

        PaymentService._ensure_unique_refund_id(db, order_id, cleaned_refund_id)

        cleaned_note = note.strip() if note and note.strip() else "Pending payment-provider webhook verification"
        payment = (
            db.query(Payment)
            .filter(Payment.orderId == order.id)
            .order_by(Payment.id.desc())
            .first()
        )
        if payment:
            payment.status = "refund_pending"
            payment.refundId = cleaned_refund_id
            payment.refundActorUserId = actor_user.id if actor_user else None
            payment.refundNote = cleaned_note
        else:
            payment = Payment(
                orderId=order.id,
                refundId=cleaned_refund_id,
                amount=order.totalAmount,
                currency="INR",
                status="refund_pending",
                method=order.paymentMethod or "UPI",
                refundActorUserId=actor_user.id if actor_user else None,
                refundNote=cleaned_note,
            )
            db.add(payment)

        db.commit()
        db.refresh(order)
        db.refresh(payment)

        unsupported_msg = (
            "Live payment-gateway verification is not configured. Refund cannot be marked "
            "'refunded' from manual input alone and remains 'refund_pending' awaiting a "
            "verified provider webhook."
        )
        return JSONResponse(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            content={
                "success": False,
                "detail": unsupported_msg,
                "message": unsupported_msg,
                "order": {
                    "id": order.id,
                    "orderNumber": order.orderNumber,
                    "status": order.status,
                    "paymentStatus": order.paymentStatus,
                },
                "payment": {
                    "id": payment.id,
                    "orderId": payment.orderId,
                    "paymentId": payment.paymentId,
                    "refundId": payment.refundId,
                    "amount": payment.amount,
                    "status": payment.status,
                    "method": payment.method,
                    "refundActorUserId": payment.refundActorUserId,
                    "refundNote": payment.refundNote,
                },
            },
        )

    @staticmethod
    def apply_verified_provider_webhook(
        db: Session,
        order_id: int,
        provider_refund_id: str,
        provider_status: str = "refunded",
        note: Optional[str] = None,
    ) -> dict:
        """
        Applies a cryptographically verified payment-provider refund settlement webhook.
        """
        cleaned_refund_id = (provider_refund_id or "").strip()
        if len(cleaned_refund_id) < 3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Valid payment provider refund ID is required (at least 3 characters).",
            )

        order = db.query(Order).filter(Order.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

        if (order.paymentStatus or "").strip().lower() != "refund_pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot confirm refund when paymentStatus is '{order.paymentStatus}'. "
                    "Order must be in 'refund_pending' status."
                ),
            )

        PaymentService._ensure_unique_refund_id(db, order_id, cleaned_refund_id)

        normalized_provider_status = (provider_status or "").strip().lower()
        if normalized_provider_status not in ("refunded", "processed", "settled"):
            return {
                "success": False,
                "message": f"Webhook status '{provider_status}' keeps order in refund_pending.",
                "order": {
                    "id": order.id,
                    "orderNumber": order.orderNumber,
                    "status": order.status,
                    "paymentStatus": order.paymentStatus,
                },
            }

        now = datetime.utcnow()
        order.paymentStatus = "refunded"
        cleaned_note = note.strip() if note and note.strip() else "Verified provider refund webhook"

        payment = (
            db.query(Payment)
            .filter(Payment.orderId == order.id)
            .order_by(Payment.id.desc())
            .first()
        )
        if payment:
            payment.status = "refunded"
            payment.refundId = cleaned_refund_id
            payment.refundNote = cleaned_note
            payment.refundConfirmedAt = now
        else:
            payment = Payment(
                orderId=order.id,
                refundId=cleaned_refund_id,
                amount=order.totalAmount,
                currency="INR",
                status="refunded",
                method=order.paymentMethod or "UPI",
                refundNote=cleaned_note,
                refundConfirmedAt=now,
            )
            db.add(payment)

        notif = Notification(
            userId=order.customerId,
            title=f"Refund Completed for {order.orderNumber}",
            message=(
                f"Your refund of ₹{order.totalAmount:.0f} has been verified by the payment "
                f"provider (Ref: {cleaned_refund_id})."
            ),
            type="payment",
            isRead=False,
        )
        db.add(notif)
        db.commit()
        db.refresh(order)
        db.refresh(payment)

        return {
            "success": True,
            "message": "Refund confirmed via verified payment provider webhook.",
            "order": {
                "id": order.id,
                "orderNumber": order.orderNumber,
                "status": order.status,
                "paymentStatus": order.paymentStatus,
            },
            "payment": {
                "id": payment.id,
                "orderId": payment.orderId,
                "paymentId": payment.paymentId,
                "refundId": payment.refundId,
                "amount": payment.amount,
                "status": payment.status,
                "method": payment.method,
                "refundConfirmedAt": str(payment.refundConfirmedAt),
            },
        }
