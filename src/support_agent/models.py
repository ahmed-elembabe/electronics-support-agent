from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

OrderId = Annotated[
    int, Field(ge=1, le=999_999, description="Order number, digits only, for example 1042.")
]
Sku = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z0-9-]{3,20}$"),
    Field(description="Product code exactly as returned by the order lookup."),
]


class ReturnReason(StrEnum):
    DAMAGED_IN_DELIVERY = "damaged_in_delivery"
    WRONG_ITEM = "wrong_item"
    FAULTY = "faulty"
    CHANGE_OF_MIND = "change_of_mind"


class Resolution(StrEnum):
    REFUND = "refund"
    REPLACEMENT = "replacement"
    REPAIR = "repair"


class ErrorCode(StrEnum):
    INVALID_INPUT = "invalid_input"
    ORDER_NOT_FOUND = "order_not_found"
    ITEM_NOT_IN_ORDER = "item_not_in_order"
    MISSING_DETAILS = "missing_details"
    NOT_ELIGIBLE = "not_eligible"
    RESOLUTION_NOT_ALLOWED = "resolution_not_allowed"
    APPROVAL_INVALID = "approval_invalid"
    DRAFT_OUTDATED = "draft_outdated"
    DUPLICATE_REQUEST = "duplicate_request"
    DATABASE_ERROR = "database_error"
    INDEX_NOT_BUILT = "index_not_built"


# أي مدخل فيه خانة زيادة بيترفض
# كده الموديل ما يقدرش يبعت خانة موافقة من عنده
class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ToolOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# كل فشل متوقع بيرجع بالشكل ده بدل ما البرنامج يقع
class ToolError(ToolOutput):
    ok: Literal[False] = False
    code: ErrorCode
    message: str
    retryable: bool = False


class LookupOrderInput(ToolInput):
    order_id: OrderId


class OrderItem(ToolOutput):
    sku: str
    name: str
    category: str
    quantity: int
    unit_price_egp: int
    has_return_request: bool


class OrderDetails(ToolOutput):
    ok: Literal[True] = True
    order_id: int
    status: Literal["processing", "shipped", "delivered", "cancelled"]
    ordered_on: date
    delivered_on: date | None
    items: list[OrderItem]


class EligibilityInput(ToolInput):
    order_id: OrderId
    sku: Sku
    reason: ReturnReason = Field(description="Why the customer wants to return the item.")
    item_opened: bool | None = Field(
        default=None,
        description=(
            "Whether the package was opened. Needed for change_of_mind only. "
            "Leave empty if the customer has not said."
        ),
    )


class EligibilityStatus(StrEnum):
    ELIGIBLE = "eligible"
    NOT_ELIGIBLE = "not_eligible"
    NEEDS_DETAILS = "needs_details"


class EligibilityRule(StrEnum):
    NOT_DELIVERED = "not_delivered"
    ALREADY_REQUESTED = "already_requested"
    DAMAGE_REPORT_WINDOW = "damage_report_window"
    FAULTY_EXCHANGE_WINDOW = "faulty_exchange_window"
    WARRANTY = "warranty"
    RETURN_WINDOW = "return_window"
    NON_RETURNABLE_CATEGORY = "non_returnable_category"
    OPENED_ITEM = "opened_item"


class EligibilityResult(ToolOutput):
    ok: Literal[True] = True
    order_id: int
    sku: str
    status: EligibilityStatus
    rule: EligibilityRule
    explanation: str
    allowed_resolutions: list[Resolution] = []
    deadline: date | None = None
    missing_details: list[str] = []


class PrepareReturnInput(EligibilityInput):
    resolution: Resolution = Field(
        description="What the customer chose from the resolutions the eligibility check allowed."
    )
    customer_statement: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ] = Field(description="The customer's own description of the problem.")


# ده اقتراح بس ولسه ما اتحفظش في الداتابيز
class ReturnDraft(ToolOutput):
    ok: Literal[True] = True
    saved: Literal[False] = False
    order_id: int
    sku: str
    product_name: str
    quantity: int
    reason: ReturnReason
    item_opened: bool | None
    resolution: Resolution
    refund_amount_egp: int
    customer_statement: str
    requested_on: date


# الموافقة بييجي بيها برنامج الموظف ومش بتمر على الموديل خالص
# التوقيع محسوب بمفتاح سري الموديل ما يعرفوش
# وبيربط الموافقة بالطلب اللي الموظف شافه بالظبط
# signature
class StaffApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    staff_id: str
    signature: str


class SavedReturnRequest(ToolOutput):
    ok: Literal[True] = True
    saved: Literal[True] = True
    request_id: int
    order_id: int
    sku: str
    resolution: Resolution
    refund_amount_egp: int
    approved_by: str


# القرار النهائي للرد على العميل
class Decision(StrEnum):
    RETURN_CREATED = "return_created"
    ASK_CUSTOMER = "ask_customer"
    REFUSE = "refuse"
    ANSWER = "answer"
    HANDOVER_TO_STAFF = "handover_to_staff"


# الشكل الثابت لآخر رد من الموديل
class AgentReply(BaseModel):
    """The final reply to the customer. Use it once, when no more tools are needed."""

    decision: Decision = Field(
        description=(
            "return_created: a return request was saved. "
            "ask_customer: a detail or a choice is missing. "
            "refuse: the policy or staff do not allow the request. "
            "answer: an information question was answered. "
            "handover_to_staff: no document covers it, or the tools are failing."
        )
    )
    resolution: Resolution | None = Field(
        default=None, description="Set only when decision is return_created."
    )
    message: str = Field(description="The reply to send to the customer.")
    sources: list[str] = Field(
        default=[],
        description="File names of the store documents used, as returned by the document search.",
    )
