from datetime import datetime
from typing import Literal, NotRequired, TypedDict


class JobRow(TypedDict):
    tenant_id: str
    id: str
    request_id: str
    lease_generation: int
    manual_query: bool


class OrderRow(TypedDict):
    order_no: str
    paid_at: datetime | None
    shipped_at: datetime | None
    refund_state: str
    amount_minor: int
    currency: str


class RequestRow(TypedDict):
    state: str
    start_by: datetime | None
    order_no: str
    amount_minor: int
    currency: str


class LeaseRow(TypedDict):
    manual_query: bool
    reconcile_attempts: int
    timed_out: bool | None


class OperationRow(TypedDict):
    payment_key: str


class PaymentRequest(TypedDict):
    payment_key: str
    tenant_id: str
    order_no: str
    amount_minor: int
    currency: str


class PaymentResult(PaymentRequest):
    state: Literal['pending', 'succeeded', 'failed']
    channel_ref: NotRequired[str | None]
