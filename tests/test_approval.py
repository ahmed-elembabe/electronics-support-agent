from dataclasses import replace
from datetime import timedelta

import pytest

from support_agent.approval import approve, save_return_request
from support_agent.db import connect
from support_agent.models import StaffApproval
from support_agent.tools import lookup_order, prepare_return_request


@pytest.fixture
def draft(context):
    return prepare_return_request(
        context,
        {
            "order_id": 1042,
            "sku": "HDP-WAVE",
            "reason": "damaged_in_delivery",
            "resolution": "refund",
            "customer_statement": "The headband is broken.",
        },
    )


def approval_for(context, draft, staff_id="staff-01"):
    return approve(draft, staff_id, context.approval_secret)


def test_save_after_staff_approval(context, draft):
    saved = save_return_request(context, draft, approval_for(context, draft))
    assert saved.ok and saved.approved_by == "staff-01" and saved.refund_amount_egp == 2400
    assert lookup_order(context, {"order_id": 1042}).items[0].has_return_request


def test_forged_approval_is_refused(context, draft):
    forged = StaffApproval(staff_id="staff-01", signature="0" * 64)
    assert save_return_request(context, draft, forged).code == "approval_invalid"
    other_secret = approve(draft, "staff-01", "guessed")
    assert save_return_request(context, draft, other_secret).code == "approval_invalid"


def test_nothing_is_saved_without_a_secret(context, draft):
    no_secret = replace(context, approval_secret="")
    approval = approve(draft, "staff-01", "")
    assert save_return_request(no_secret, draft, approval).code == "approval_invalid"


# الموظف وافق على مبلغ معين فأي تعديل بعد كده بيبطل الموافقة
def test_approval_does_not_cover_a_changed_draft(context, draft):
    approval = approval_for(context, draft)
    changed = draft.model_copy(update={"refund_amount_egp": 9999})
    assert save_return_request(context, changed, approval).code == "approval_invalid"
    # حتى لو الموظف وافق على مبلغ غلط الداتابيز هي المرجع
    signed = approval_for(context, changed)
    assert save_return_request(context, changed, signed).code == "draft_outdated"


@pytest.mark.parametrize("staff_id", ["staff-02", "nobody"])
def test_inactive_or_unknown_staff(context, draft, staff_id):
    approval = approval_for(context, draft, staff_id)
    assert save_return_request(context, draft, approval).code == "approval_invalid"


def test_duplicate_is_refused(context, draft):
    approval = approval_for(context, draft)
    assert save_return_request(context, draft, approval).ok
    assert save_return_request(context, draft, approval).code == "duplicate_request"


def test_eligibility_is_checked_again(context, draft):
    with connect(context.db_path) as connection:
        connection.execute(
            "UPDATE orders SET status = 'cancelled', delivered_on = NULL WHERE id = 1042"
        )
    result = save_return_request(context, draft, approval_for(context, draft))
    assert result.code == "not_eligible"
    assert not lookup_order(context, {"order_id": 1042}).items[0].has_return_request


# العميل طلب في آخر يوم والموظف وافق تاني يوم فالحق لسه محفوظ
def test_late_approval_keeps_the_request_date(context):
    draft = prepare_return_request(
        context,
        {
            "order_id": 1045,
            "sku": "HDP-WAVE",
            "reason": "damaged_in_delivery",
            "resolution": "replacement",
            "customer_statement": "Cracked.",
        },
    )
    approval = approval_for(context, draft)
    too_late = replace(context, today=context.today + timedelta(days=4))
    assert save_return_request(too_late, draft, approval).code == "draft_outdated"
    next_day = replace(context, today=context.today + timedelta(days=1))
    assert save_return_request(next_day, draft, approval).ok


def test_database_failure(broken_context, context, draft):
    result = save_return_request(broken_context, draft, approval_for(context, draft))
    assert result.code == "database_error"
