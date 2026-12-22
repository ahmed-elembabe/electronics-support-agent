from datetime import date

import pytest

from support_agent.db import connect
from support_agent.models import PrepareReturnInput
from support_agent.policy import WARRANTY_MONTHS, add_months
from support_agent.seed import PRODUCTS
from support_agent.tools import (
    MODEL_TOOLS,
    check_eligibility,
    lookup_order,
    prepare_return_request,
)


def check(context, order_id, sku, reason, item_opened=None):
    return check_eligibility(
        context,
        {"order_id": order_id, "sku": sku, "reason": reason, "item_opened": item_opened},
    )


DAMAGED_1042 = {
    "order_id": 1042,
    "sku": "HDP-WAVE",
    "reason": "damaged_in_delivery",
    "resolution": "refund",
    "customer_statement": "The headband is broken.",
}


def test_lookup_returns_order_and_items(context):
    order = lookup_order(context, {"order_id": 1054})
    assert order.ok and order.status == "delivered"
    assert order.delivered_on == date(2027, 1, 9)
    assert [(item.sku, item.quantity) for item in order.items] == [
        ("CHR-65W", 2),
        ("LAP-AERO14", 1),
    ]


def test_lookup_never_returns_customer_data(context):
    text = lookup_order(context, {"order_id": 1042}).model_dump_json()
    assert "Customer" not in text and "@" not in text and "000-" not in text


def test_lookup_shows_existing_return_request(context):
    assert lookup_order(context, {"order_id": 1053}).items[0].has_return_request
    assert not lookup_order(context, {"order_id": 1042}).items[0].has_return_request


def test_lookup_unknown_order(context):
    assert lookup_order(context, {"order_id": 9999}).code == "order_not_found"


@pytest.mark.parametrize("order_id", ["1042 OR 1=1", -1, None, 10**30])
def test_lookup_rejects_invalid_order_id(context, order_id):
    error = lookup_order(context, {"order_id": order_id})
    assert error.code == "invalid_input"
    assert "1=1" not in error.message


@pytest.mark.parametrize("tool", [lookup_order, check_eligibility, prepare_return_request])
def test_database_failure_is_a_structured_error(broken_context, tool):
    arguments = {"order_id": 1042} if tool is lookup_order else dict(DAMAGED_1042)
    if tool is check_eligibility:
        arguments = {key: arguments[key] for key in ("order_id", "sku", "reason")}
    error = tool(broken_context, arguments)
    assert error.code == "database_error" and error.retryable
    assert not broken_context.db_path.exists()


# اليوم الأخير مسموح واليوم اللي بعده مرفوض
@pytest.mark.parametrize(
    ("order_id", "sku", "reason", "opened", "status", "rule"),
    [
        (1043, "LAP-AERO14", "change_of_mind", False, "eligible", "return_window"),
        (1044, "PHN-NOVA5", "change_of_mind", False, "not_eligible", "return_window"),
        (1045, "HDP-WAVE", "damaged_in_delivery", None, "eligible", "damage_report_window"),
        (1046, "WCH-PULSE", "damaged_in_delivery", None, "not_eligible", "damage_report_window"),
        (1046, "WCH-PULSE", "wrong_item", None, "not_eligible", "damage_report_window"),
        (1043, "LAP-AERO14", "faulty", None, "eligible", "faulty_exchange_window"),
        (1044, "PHN-NOVA5", "faulty", None, "eligible", "warranty"),
        (1048, "LAP-AERO14", "faulty", None, "eligible", "warranty"),
        (1047, "CHR-65W", "faulty", None, "not_eligible", "warranty"),
        (1049, "PHN-NOVA5", "change_of_mind", False, "not_eligible", "not_delivered"),
        (1050, "WCH-PULSE", "faulty", None, "not_eligible", "not_delivered"),
        (1055, "PHN-NOVA5", "faulty", None, "not_eligible", "not_delivered"),
        (1051, "EAR-MINI", "change_of_mind", False, "not_eligible", "non_returnable_category"),
        (1051, "EAR-MINI", "damaged_in_delivery", True, "eligible", "damage_report_window"),
        (1052, "GFT-500", "change_of_mind", False, "not_eligible", "non_returnable_category"),
        (1052, "GFT-500", "faulty", None, "eligible", "faulty_exchange_window"),
        (1053, "HDP-WAVE", "faulty", None, "not_eligible", "already_requested"),
        (1043, "LAP-AERO14", "change_of_mind", True, "not_eligible", "opened_item"),
    ],
)
def test_eligibility_rules(context, order_id, sku, reason, opened, status, rule):
    result = check(context, order_id, sku, reason, opened)
    assert (result.status, result.rule) == (status, rule)


def test_eligibility_asks_when_opened_is_unknown(context):
    result = check(context, 1043, "LAP-AERO14", "change_of_mind")
    assert result.status == "needs_details"
    assert result.missing_details == ["item_opened"]
    assert result.allowed_resolutions == []


def test_warranty_gives_repair_only(context):
    assert check(context, 1048, "LAP-AERO14", "faulty").allowed_resolutions == ["repair"]


def test_eligibility_wrong_product_or_order(context):
    assert check(context, 1042, "LAP-AERO14", "faulty").code == "item_not_in_order"
    assert check(context, 9999, "LAP-AERO14", "faulty").code == "order_not_found"
    assert check(context, 1042, "x' OR '1'='1", "faulty").code == "invalid_input"
    assert check(context, 1042, "HDP-WAVE", "bored").code == "invalid_input"


def test_every_category_has_a_warranty_rule():
    assert {category for _, _, category, _ in PRODUCTS} == set(WARRANTY_MONTHS)


def test_add_months_uses_last_day_of_short_month():
    assert add_months(date(2027, 8, 31), 6) == date(2028, 2, 29)
    assert add_months(date(2026, 12, 1), 12) == date(2027, 12, 1)


def count_requests(context):
    with connect(context.db_path) as connection:
        return connection.execute("SELECT COUNT(*) FROM return_requests").fetchone()[0]


def test_prepare_builds_draft_and_writes_nothing(context):
    before = count_requests(context)
    draft = prepare_return_request(context, DAMAGED_1042)
    assert draft.ok and draft.saved is False
    assert draft.refund_amount_egp == 2400
    assert count_requests(context) == before


def test_refund_covers_the_whole_line(context):
    arguments = {**DAMAGED_1042, "order_id": 1054, "sku": "CHR-65W"}
    assert prepare_return_request(context, arguments).refund_amount_egp == 1300
    arguments["resolution"] = "replacement"
    assert prepare_return_request(context, arguments).refund_amount_egp == 0


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"order_id": 1046, "sku": "WCH-PULSE"}, "not_eligible"),
        ({"resolution": "repair"}, "resolution_not_allowed"),
        ({"reason": "change_of_mind"}, "missing_details"),
        ({"order_id": 9999}, "order_not_found"),
        ({"customer_statement": "  "}, "invalid_input"),
        ({"approved_by": "staff-01"}, "invalid_input"),
    ],
)
def test_prepare_failures(context, changes, code):
    assert prepare_return_request(context, {**DAMAGED_1042, **changes}).code == code


# الموديل ملوش طريق للحفظ ولا خانة يكتب فيها موافقة
def test_model_cannot_save_or_approve():
    assert "save_return_request" not in {tool.__name__ for tool in MODEL_TOOLS}
    fields = set(PrepareReturnInput.model_fields)
    assert not any("approv" in name or "staff" in name for name in fields)
