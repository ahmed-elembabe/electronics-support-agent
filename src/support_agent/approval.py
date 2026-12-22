import hashlib
import hmac
import logging
import sqlite3
from datetime import timedelta

from support_agent import policy
from support_agent.db import connect
from support_agent.models import (
    ErrorCode,
    PrepareReturnInput,
    ReturnDraft,
    SavedReturnRequest,
    StaffApproval,
    ToolError,
)
from support_agent.tools.base import ToolContext, database_error
from support_agent.tools.return_request import build_draft

logger = logging.getLogger(__name__)


# توقيع على محتوى الطلب واسم الموظف
# لو أي حاجة فيهم اتغيرت أو المفتاح مختلف التوقيع مش هيطابق
# HMAC-SHA256
def sign(draft: ReturnDraft, staff_id: str, secret: str) -> str:
    content = f"{staff_id}\n{draft.model_dump_json()}"
    return hmac.new(secret.encode(), content.encode(), hashlib.sha256).hexdigest()


# شاشة الموظف بتناديها بعد ما يوافق على الطلب اللي قدامه
def approve(draft: ReturnDraft, staff_id: str, secret: str) -> StaffApproval:
    return StaffApproval(staff_id=staff_id, signature=sign(draft, staff_id, secret))


# بتحفظ الطلب بعد موافقة الموظف
# الدالة دي مش أداة للموديل وبيناديها برنامج الموظف بس
def save_return_request(
    context: ToolContext, draft: ReturnDraft, approval: StaffApproval
) -> SavedReturnRequest | ToolError:
    expected = sign(draft, approval.staff_id, context.approval_secret)
    # من غير مفتاح سري كل الموافقات مرفوضة
    if not context.approval_secret or not hmac.compare_digest(approval.signature, expected):
        return ToolError(
            code=ErrorCode.APPROVAL_INVALID,
            message="The approval is not valid for this draft.",
        )
    age = context.today - draft.requested_on
    if not timedelta(0) <= age <= timedelta(days=policy.DRAFT_VALID_DAYS):
        return ToolError(
            code=ErrorCode.DRAFT_OUTDATED,
            message="The draft has expired. Prepare a new one.",
        )

    try:
        with connect(context.db_path) as connection:
            # بنحجز الكتابة من الأول عشان مفيش طلب تاني يدخل بين الفحص والحفظ
            connection.execute("BEGIN IMMEDIATE")
            saved = _check_and_insert(context, connection, draft, approval)
            connection.execute("ROLLBACK" if isinstance(saved, ToolError) else "COMMIT")
            return saved
    except sqlite3.Error:
        logger.exception("Database failure in save_return_request")
        return database_error()


def _check_and_insert(
    context: ToolContext,
    connection: sqlite3.Connection,
    draft: ReturnDraft,
    approval: StaffApproval,
) -> SavedReturnRequest | ToolError:
    staff = connection.execute(
        "SELECT 1 FROM staff WHERE id = ? AND active = 1", (approval.staff_id,)
    ).fetchone()
    if staff is None:
        return ToolError(
            code=ErrorCode.APPROVAL_INVALID,
            message="The approval does not come from an active staff member.",
        )

    duplicate = connection.execute(
        "SELECT 1 FROM return_requests WHERE order_id = ? AND sku = ?", (draft.order_id, draft.sku)
    ).fetchone()
    if duplicate is not None:
        return ToolError(
            code=ErrorCode.DUPLICATE_REQUEST,
            message="A return request already exists for this item.",
        )

    # بنبني الطلب من جديد ونقارنه باللي الموظف وافق عليه
    # المدد بتتحسب بيوم طلب العميل عشان ما يخسرش حقه لو الموظف اتأخر
    fresh = build_draft(
        connection,
        PrepareReturnInput(
            order_id=draft.order_id,
            sku=draft.sku,
            reason=draft.reason,
            item_opened=draft.item_opened,
            resolution=draft.resolution,
            customer_statement=draft.customer_statement,
        ),
        requested_on=draft.requested_on,
    )
    if isinstance(fresh, ToolError):
        return fresh
    if fresh != draft:
        return ToolError(
            code=ErrorCode.DRAFT_OUTDATED,
            message="The order data changed after the draft was prepared. Prepare a new one.",
        )

    cursor = connection.execute(
        """
        INSERT INTO return_requests (
            order_id, sku, reason, resolution, refund_amount_egp,
            customer_statement, requested_on, approved_by, approved_on
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            draft.order_id,
            draft.sku,
            draft.reason,
            draft.resolution,
            draft.refund_amount_egp,
            draft.customer_statement,
            draft.requested_on.isoformat(),
            approval.staff_id,
            context.today.isoformat(),
        ),
    )
    return SavedReturnRequest(
        request_id=cursor.lastrowid,
        order_id=draft.order_id,
        sku=draft.sku,
        resolution=draft.resolution,
        refund_amount_egp=draft.refund_amount_egp,
        approved_by=approval.staff_id,
    )
