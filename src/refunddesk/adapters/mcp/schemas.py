from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
                                       min_length=1, max_length=128)]
Reason = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
                                         min_length=1, max_length=2000)]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class OrderInput(Input):
    order_no: Name


class CreateInput(OrderInput):
    reason: Reason


class StatusInput(Input):
    request_id: Name
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=100000)


class CancelInput(Input):
    request_id: Name
    reason: Reason


class Operation(Input):
    confirmation_id: Name
    idempotency_key: Name


class OrderOut(BaseModel):
    order_no: str
    amount_minor: int
    currency: Literal['CNY']
    paid_at: datetime | None
    shipped_at: datetime | None
    refund_state: Literal['none', 'reserved', 'refunded']
    refundable_amount_minor: int


class EvaluationOut(BaseModel):
    eligible: bool
    reason_codes: list[str]
    amount_minor: int
    currency: str
    policy_version: str
    evaluated_at: datetime


class RefundOut(BaseModel):
    request_id: str
    order_no: str
    state: Literal['pending', 'approved', 'executing', 'reconciling', 'manual',
                   'succeeded', 'failed', 'closed']
    amount_minor: int
    currency: str
    policy_version: str
    approve_by: datetime
    start_by: datetime | None
    close_reason: str | None


class TimelineOut(BaseModel):
    occurred_at: datetime
    action: str
    state: str | None


class PaymentOut(BaseModel):
    state: str


class StatusOut(BaseModel):
    request: RefundOut
    timeline: list[TimelineOut]
    payment: PaymentOut | None
    limit: int
    offset: int
    next_action: str


class PolicyOut(BaseModel):
    version: str
    effective_at: datetime
    rules: dict[str, object]


class ErrorOut(BaseModel):
    code: str
    message: str
    retryable: bool
    trace_id: str
