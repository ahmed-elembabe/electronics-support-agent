import sqlite3
from datetime import date

from support_agent.db import connect
from support_agent.models import (
    EligibilityInput,
    EligibilityStatus,
    ErrorCode,
    PrepareReturnInput,
    Resolution,
    ReturnDraft,
    ToolError,
)
from support_agent.tools.base import ToolContext, checked_tool
from support_agent.tools.eligibility import evaluate


# بتجهز طلب استرجاع عشان الموظف يراجعه ومش بتكتب أي حاجة في الداتابيز
# الحفظ موجود في ملف تاني والموديل ما بيوصلوش
# support_agent/approval.py
@checked_tool(PrepareReturnInput)
def prepare_return_request(
    context: ToolContext, arguments: PrepareReturnInput
) -> ReturnDraft | ToolError:
    with connect(context.db_path) as connection:
        return build_draft(connection, arguments, requested_on=context.today)


def build_draft(
    connection: sqlite3.Connection, arguments: PrepareReturnInput, requested_on: date
) -> ReturnDraft | ToolError:
    eligibility = evaluate(
        connection,
        EligibilityInput(
            order_id=arguments.order_id,
            sku=arguments.sku,
            reason=arguments.reason,
            item_opened=arguments.item_opened,
        ),
        requested_on,
    )
    if isinstance(eligibility, ToolError):
        return eligibility
    if eligibility.status is EligibilityStatus.NEEDS_DETAILS:
        return ToolError(code=ErrorCode.MISSING_DETAILS, message=eligibility.explanation)
    if eligibility.status is EligibilityStatus.NOT_ELIGIBLE:
        return ToolError(code=ErrorCode.NOT_ELIGIBLE, message=eligibility.explanation)
    if arguments.resolution not in eligibility.allowed_resolutions:
        allowed = ", ".join(eligibility.allowed_resolutions)
        return ToolError(
            code=ErrorCode.RESOLUTION_NOT_ALLOWED,
            message=f"Allowed resolutions for this item: {allowed}.",
        )

    item = connection.execute(
        """
        SELECT p.name, i.quantity, i.unit_price_egp
        FROM order_items AS i
        JOIN products AS p ON p.sku = i.sku
        WHERE i.order_id = ? AND i.sku = ?
        """,
        (arguments.order_id, arguments.sku),
    ).fetchone()

    # الفلوس بتتحسب من سعر الشراء في الداتابيز ومش بتيجي من الموديل
    is_refund = arguments.resolution is Resolution.REFUND
    refund_amount = item["quantity"] * item["unit_price_egp"] if is_refund else 0

    return ReturnDraft(
        order_id=arguments.order_id,
        sku=arguments.sku,
        product_name=item["name"],
        quantity=item["quantity"],
        reason=arguments.reason,
        item_opened=arguments.item_opened,
        resolution=arguments.resolution,
        refund_amount_egp=refund_amount,
        customer_statement=arguments.customer_statement,
        requested_on=requested_on,
    )
