import os
from datetime import date
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from support_agent import approval as approvals
from support_agent import tools
from support_agent.db import DEFAULT_DB_PATH
from support_agent.models import (
    OrderId,
    Resolution,
    ReturnDraft,
    ReturnReason,
    Sku,
    StaffApproval,
)

server = FastMCP("electronics-store", log_level="WARNING")


# السيرفر بياخد إعداداته من البرنامج اللي شغله ومش من الموديل
def _context() -> tools.ToolContext:
    today = os.environ.get("STORE_TODAY")
    return tools.ToolContext(
        db_path=Path(os.environ.get("STORE_DB_PATH", DEFAULT_DB_PATH)),
        today=date.fromisoformat(today) if today else date.today(),
        approval_secret=os.environ.get("APPROVAL_SECRET", ""),
    )


@server.tool()
def lookup_order(order_id: OrderId) -> dict:
    """Get the status, delivery date and items of one order."""
    return tools.lookup_order(_context(), {"order_id": order_id}).model_dump(mode="json")


@server.tool()
def prepare_return_request(
    order_id: OrderId,
    sku: Sku,
    reason: ReturnReason,
    resolution: Resolution,
    customer_statement: Annotated[str, Field(min_length=1, max_length=500)],
    item_opened: bool | None = None,
) -> dict:
    """Build a return request for staff to review. Nothing is saved."""
    arguments = {
        "order_id": order_id,
        "sku": sku,
        "reason": reason,
        "resolution": resolution,
        "customer_statement": customer_statement,
        "item_opened": item_opened,
    }
    return tools.prepare_return_request(_context(), arguments).model_dump(mode="json")


# السيرفر بيراجع توقيع الموظف بنفسه
# فحتى لو أي برنامج نادى الأداة دي من غير موافقة مش هتحفظ حاجة
@server.tool()
def save_return_request(draft: ReturnDraft, approval: StaffApproval) -> dict:
    """Save a reviewed return request. Requires a signed staff approval."""
    return approvals.save_return_request(_context(), draft, approval).model_dump(mode="json")


if __name__ == "__main__":
    server.run(transport="stdio")
