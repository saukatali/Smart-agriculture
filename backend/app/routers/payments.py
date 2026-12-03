import hmac
import hashlib
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.core.config import settings
from app.database.connection import get_db
from app.models.user import User
from app.schemas.order import PaymentCaptureWebhookRequest, RefundConfirmRequest, RefundWebhookRequest
from app.services.payment_service import PaymentService
from app.dependencies.authentication import get_current_user, require_admin

router = APIRouter(prefix="/api/payments", tags=["Payments"])


class PaymentRecordRequest(BaseModel):
    orderId: int
    amount: float
    method: str = "COD"


def _verify_webhook_signature(raw_body: bytes, provided_sig: str) -> None:
    secret = (settings.PAYMENT_GATEWAY_WEBHOOK_SECRET or "").strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Payment provider webhook secret is not configured.",
        )
    expected_sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not provided_sig or not hmac.compare_digest(expected_sig, provided_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid payment provider webhook signature.",
        )


@router.post("/record", summary="Record pending payment intent (never marks paid)")
def record_payment(
    data: PaymentRecordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payment = PaymentService.record_payment(
        db,
        data.orderId,
        data.amount,
        data.method,
        actor_user=current_user,
    )
    return {
        "success": True,
        "message": "Payment intent recorded in 'pending' status awaiting gateway capture verification.",
        "paymentId": payment.id,
        "paymentStatus": payment.status,
    }


@router.post("/webhook/capture", summary="Verified payment-provider webhook to mark payment captured/paid (idempotent)")
async def capture_webhook(
    request: Request,
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    provided_sig = (request.headers.get("X-Provider-Signature") or "").strip()
    _verify_webhook_signature(raw_body, provided_sig)

    try:
        payload = PaymentCaptureWebhookRequest.model_validate_json(raw_body)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid capture webhook payload: {exc}",
        )

    return PaymentService.apply_verified_capture_webhook(
        db,
        order_id=payload.orderId,
        provider_payment_id=payload.providerPaymentId,
        amount=payload.amount,
        currency=payload.currency,
        provider_status=payload.status,
        razorpay_order_id=payload.razorpayOrderId,
        verified_signature=provided_sig,
    )


@router.post("/refund/confirm", summary="Log refund reference (requires gateway/webhook verification before refunded state)")
def confirm_refund(
    data: RefundConfirmRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return PaymentService.confirm_refund(
        db,
        order_id=data.orderId,
        provider_refund_id=data.providerRefundId,
        note=data.note,
        actor_user=current_user,
    )


@router.post("/webhook/refund", summary="Verified payment-provider webhook to mark refund completed (idempotent)")
async def refund_webhook(
    request: Request,
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    provided_sig = (request.headers.get("X-Provider-Signature") or "").strip()
    _verify_webhook_signature(raw_body, provided_sig)

    try:
        payload = RefundWebhookRequest.model_validate_json(raw_body)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid webhook payload: {exc}",
        )

    return PaymentService.apply_verified_provider_webhook(
        db,
        order_id=payload.orderId,
        provider_refund_id=payload.providerRefundId,
        provider_status=payload.status,
        note=payload.note,
    )
