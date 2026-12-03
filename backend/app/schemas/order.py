from typing import Optional, Any
from datetime import datetime
from pydantic import BaseModel, Field, field_validator


def _validate_trimmed_non_empty(value: str, min_len: int, field_label: str) -> str:
    cleaned = value.strip()
    if len(cleaned) < min_len:
        raise ValueError(f"{field_label} must be at least {min_len} non-whitespace characters.")
    return cleaned


class OrderItemCreate(BaseModel):
    productId: Optional[int] = None
    productName: str
    quantity: float = Field(..., gt=0)
    price: float = Field(..., ge=0)


class OrderCreate(BaseModel):
    deliveryAddress: str = "Flat 402, Shivalik Residency, Ahmedabad, Gujarat"
    paymentMethod: str = "COD"
    customerName: Optional[str] = "Priya Sharma"
    customerMobile: Optional[str] = "+91 98765 43212"
    directItem: Optional[dict[str, Any]] = None


class OrderStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(pending|confirmed|processing|shipped|delivered|cancelled|rejected)$")
    reason: Optional[str] = Field(default=None, max_length=500)


class CustomerCancelRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class AdminCancelRequest(BaseModel):
    reason: str = Field(..., max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        return _validate_trimmed_non_empty(v, 3, "Cancellation reason")


class RefundConfirmRequest(BaseModel):
    orderId: int
    providerRefundId: str = Field(..., max_length=255)
    note: Optional[str] = Field(default=None, max_length=500)

    @field_validator("providerRefundId")
    @classmethod
    def validate_provider_refund_id(cls, v: str) -> str:
        return _validate_trimmed_non_empty(v, 3, "Provider refund ID")


class PaymentCaptureWebhookRequest(BaseModel):
    orderId: int
    providerPaymentId: str = Field(..., max_length=255)
    amount: float = Field(..., gt=0)
    currency: str = Field(default="INR", max_length=10)
    status: str = Field(default="captured", max_length=50)
    razorpayOrderId: Optional[str] = Field(default=None, max_length=255)

    @field_validator("providerPaymentId")
    @classmethod
    def validate_provider_payment_id(cls, v: str) -> str:
        return _validate_trimmed_non_empty(v, 3, "Provider payment ID")


class RefundWebhookRequest(BaseModel):
    orderId: int
    providerRefundId: str = Field(..., max_length=255)
    status: str = Field(default="refunded", max_length=50)
    note: Optional[str] = Field(default=None, max_length=500)

    @field_validator("providerRefundId")
    @classmethod
    def validate_webhook_refund_id(cls, v: str) -> str:
        return _validate_trimmed_non_empty(v, 3, "Provider refund ID")


class OrderItemDetail(BaseModel):
    id: int
    productId: Optional[int] = None
    productName: str
    quantity: float
    unit: str = "kg"
    unitPrice: float
    subtotal: float
    primaryImage: Optional[str] = None

    class Config:
        from_attributes = True


class OrderTimelineStepResponse(BaseModel):
    status: str
    label: str
    description: str
    state: str
    timestamp: Optional[datetime] = None
    note: Optional[str] = None


class OrderStatusEventResponse(BaseModel):
    id: int
    orderId: int
    status: str
    actorUserId: Optional[int] = None
    actorRole: Optional[str] = None
    note: Optional[str] = None
    createdAt: Optional[datetime] = None

    class Config:
        from_attributes = True


class OrderItemResponse(BaseModel):
    id: int
    productId: Optional[int] = None
    productName: str
    quantity: float
    unitPrice: float
    subtotal: float

    class Config:
        from_attributes = True


class OrderResponse(BaseModel):
    id: int
    orderNumber: str
    customerId: int
    farmerId: Optional[int] = None
    totalAmount: float
    status: str
    deliveryAddress: Optional[str] = None
    paymentMethod: Optional[str] = "COD"
    paymentStatus: str = "pending"
    cancellationReason: Optional[str] = None
    customerName: Optional[str] = None
    customerMobile: Optional[str] = None
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None
    items: list[OrderItemResponse] = []
    timeline: list[OrderTimelineStepResponse] = []

    class Config:
        from_attributes = True
