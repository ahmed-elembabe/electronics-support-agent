import sqlite3
from datetime import date, timedelta

from support_agent import policy
from support_agent.db import connect
from support_agent.models import (
    EligibilityInput,
    EligibilityResult,
    EligibilityRule,
    EligibilityStatus,
    ErrorCode,
    Resolution,
    ReturnReason,
    ToolError,
)
from support_agent.tools.base import ToolContext, checked_tool


# بتقول المنتج ليه حق استرجاع أو ضمان ولا لا
# القرار هنا كود عادي عشان الموديل ما يخمنش في الحسابات والتواريخ
@checked_tool(EligibilityInput)
def check_eligibility(
    context: ToolContext, arguments: EligibilityInput
) -> EligibilityResult | ToolError:
    with connect(context.db_path) as connection:
        return evaluate(connection, arguments, context.today)


# نفس الفحص بس على اتصال مفتوح
# الحفظ بيستخدمها عشان الفحص والكتابة يبقوا في خطوة واحدة
def evaluate(
    connection: sqlite3.Connection, arguments: EligibilityInput, as_of: date
) -> EligibilityResult | ToolError:
    row = connection.execute(
        """
        SELECT o.status, o.delivered_on, p.category, r.id AS request_id
        FROM orders AS o
        LEFT JOIN order_items AS i ON i.order_id = o.id AND i.sku = ?
        LEFT JOIN products AS p ON p.sku = i.sku
        LEFT JOIN return_requests AS r ON r.order_id = i.order_id AND r.sku = i.sku
        WHERE o.id = ?
        """,
        (arguments.sku, arguments.order_id),
    ).fetchone()

    if row is None:
        return ToolError(
            code=ErrorCode.ORDER_NOT_FOUND,
            message=f"No order has the number {arguments.order_id}.",
        )
    if row["category"] is None:
        return ToolError(
            code=ErrorCode.ITEM_NOT_IN_ORDER,
            message=f"Order {arguments.order_id} does not contain {arguments.sku}.",
        )

    def result(
        status: EligibilityStatus, rule: EligibilityRule, explanation: str, **extra
    ) -> EligibilityResult:
        return EligibilityResult(
            order_id=arguments.order_id,
            sku=arguments.sku,
            status=status,
            rule=rule,
            explanation=explanation,
            **extra,
        )

    if row["request_id"] is not None:
        return result(
            EligibilityStatus.NOT_ELIGIBLE,
            EligibilityRule.ALREADY_REQUESTED,
            "A return request already exists for this item.",
        )
    if row["status"] != "delivered":
        return result(
            EligibilityStatus.NOT_ELIGIBLE,
            EligibilityRule.NOT_DELIVERED,
            f"The order status is {row['status']}, so there is nothing to return.",
        )

    delivered_on = date.fromisoformat(row["delivered_on"])
    category = row["category"]

    if arguments.reason in (ReturnReason.DAMAGED_IN_DELIVERY, ReturnReason.WRONG_ITEM):
        return _within(
            result,
            EligibilityRule.DAMAGE_REPORT_WINDOW,
            as_of,
            deadline=delivered_on + timedelta(days=policy.DAMAGE_REPORT_DAYS),
            resolutions=[Resolution.REFUND, Resolution.REPLACEMENT],
        )

    if arguments.reason is ReturnReason.FAULTY:
        exchange_deadline = delivered_on + timedelta(days=policy.FAULTY_EXCHANGE_DAYS)
        warranty_months = policy.WARRANTY_MONTHS[category]
        # من غير ضمان المدة القصيرة هي الوحيدة اللي بتتحسب
        if as_of <= exchange_deadline or warranty_months == 0:
            return _within(
                result,
                EligibilityRule.FAULTY_EXCHANGE_WINDOW,
                as_of,
                deadline=exchange_deadline,
                resolutions=[Resolution.REFUND, Resolution.REPLACEMENT],
            )
        return _within(
            result,
            EligibilityRule.WARRANTY,
            as_of,
            deadline=policy.add_months(delivered_on, warranty_months),
            resolutions=[Resolution.REPAIR],
        )

    # من هنا العميل غير رأيه بس والمنتج نفسه سليم
    if category in policy.NON_RETURNABLE_CATEGORIES:
        return result(
            EligibilityStatus.NOT_ELIGIBLE,
            EligibilityRule.NON_RETURNABLE_CATEGORY,
            "This product type cannot be returned for a change of mind.",
        )
    deadline = delivered_on + timedelta(days=policy.RETURN_WINDOW_DAYS)
    in_window = _within(
        result, EligibilityRule.RETURN_WINDOW, as_of, deadline, resolutions=[Resolution.REFUND]
    )
    if in_window.status is EligibilityStatus.NOT_ELIGIBLE:
        return in_window
    if arguments.item_opened is None:
        return result(
            EligibilityStatus.NEEDS_DETAILS,
            EligibilityRule.OPENED_ITEM,
            "Ask the customer whether the package has been opened.",
            deadline=deadline,
            missing_details=["item_opened"],
        )
    if arguments.item_opened:
        return result(
            EligibilityStatus.NOT_ELIGIBLE,
            EligibilityRule.OPENED_ITEM,
            "Opened items cannot be returned for a change of mind.",
        )
    return in_window


# مسموح لحد آخر يوم في المدة واليوم الأخير محسوب
def _within(
    result, rule: EligibilityRule, as_of: date, deadline: date, resolutions: list[Resolution]
) -> EligibilityResult:
    if as_of <= deadline:
        return result(
            EligibilityStatus.ELIGIBLE,
            rule,
            f"Inside the allowed period, which ends on {deadline}.",
            allowed_resolutions=resolutions,
            deadline=deadline,
        )
    return result(
        EligibilityStatus.NOT_ELIGIBLE,
        rule,
        f"The allowed period ended on {deadline}.",
        deadline=deadline,
    )
