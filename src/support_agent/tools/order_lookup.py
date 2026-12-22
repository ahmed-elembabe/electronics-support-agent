from support_agent.db import connect
from support_agent.models import (
    ErrorCode,
    LookupOrderInput,
    OrderDetails,
    OrderItem,
    ToolError,
)
from support_agent.tools.base import ToolContext, checked_tool


# بتجيب حالة الأوردر ومنتجاته
# اسم العميل وإيميله وتليفونه مش بيتقروا من الداتابيز أصلا
@checked_tool(LookupOrderInput)
def lookup_order(context: ToolContext, arguments: LookupOrderInput) -> OrderDetails | ToolError:
    with connect(context.db_path) as connection:
        order = connection.execute(
            "SELECT id, status, ordered_on, delivered_on FROM orders WHERE id = ?",
            (arguments.order_id,),
        ).fetchone()
        if order is None:
            return ToolError(
                code=ErrorCode.ORDER_NOT_FOUND,
                message=f"No order has the number {arguments.order_id}.",
            )

        items = connection.execute(
            """
            SELECT i.sku, p.name, p.category, i.quantity, i.unit_price_egp,
                   r.id IS NOT NULL AS has_return_request
            FROM order_items AS i
            JOIN products AS p ON p.sku = i.sku
            LEFT JOIN return_requests AS r ON r.order_id = i.order_id AND r.sku = i.sku
            WHERE i.order_id = ?
            ORDER BY i.sku
            """,
            (arguments.order_id,),
        ).fetchall()

    return OrderDetails(
        order_id=order["id"],
        status=order["status"],
        ordered_on=order["ordered_on"],
        delivered_on=order["delivered_on"],
        items=[OrderItem(**dict(item)) for item in items],
    )
