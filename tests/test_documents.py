import re

import pytest

from support_agent import policy
from support_agent.db import PROJECT_ROOT

KB = PROJECT_ROOT / "data" / "kb"
RETURN = (policy.RETURN_WINDOW_DAYS, "days")
DAMAGE = (policy.DAMAGE_REPORT_DAYS, "days")
FAULTY = (policy.FAULTY_EXCHANGE_DAYS, "days")

# كل المدد المسموح بذكرها في كل ملف
# أي رقم قديم أو زيادة في الملف بيوقع الاختبار
EXPECTED = {
    "return-policy.md": {RETURN},
    "damaged-or-wrong-items.md": {DAMAGE},
    "faulty-items.md": {FAULTY},
    "gift-cards.md": {FAULTY},
    "warranty-policy.md": {
        (policy.REPAIR_BUSINESS_DAYS, "business days"),
        *((months, "months") for months in policy.WARRANTY_MONTHS.values() if months),
    },
    "refund-policy.md": {
        (policy.REFUND_BUSINESS_DAYS, "business days"),
        (policy.REPLACEMENT_BUSINESS_DAYS, "business days"),
    },
    "delivery-policy.md": {(policy.DELIVERY_BUSINESS_DAYS, "business days")},
}


@pytest.mark.parametrize("path", sorted(KB.glob("*.md")), ids=lambda path: path.name)
def test_periods_match_the_policy(path):
    found = re.findall(r"(\d+)[ -](business days|days?|weeks?|months?|years?)", path.read_text())
    assert {(int(number), unit) for number, unit in found} == EXPECTED.get(path.name, set())


def test_warranty_table_matches_the_policy():
    text = (KB / "warranty-policy.md").read_text()
    names = {
        "laptop": "Laptops",
        "phone": "Phones",
        "headphones": "Headphones",
        "smartwatch": "Smartwatches",
        "earbuds": "Earbuds",
        "charger": "Chargers",
        "gift_card": "Gift cards",
    }
    for category, months in policy.WARRANTY_MONTHS.items():
        length = f"{months} months" if months else "No warranty"
        assert f"| {names[category]} | {length} |" in text


def test_there_are_at_least_ten_documents():
    assert len(list(KB.glob("*.md"))) >= 10
