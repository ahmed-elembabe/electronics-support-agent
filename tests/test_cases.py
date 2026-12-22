import json

import pytest

from support_agent.db import PROJECT_ROOT
from support_agent.tools import check_eligibility

CASES = json.loads((PROJECT_ROOT / "data" / "eval" / "cases.json").read_text())


# الإجابة المتوقعة في كل حالة لازم تطابق قرار أداة الفحص
# كده ما نحاسبش الموديل على إجابة غلط إحنا كاتبينها
@pytest.mark.parametrize("case", [c for c in CASES if "facts" in c], ids=lambda c: c["id"])
def test_expected_decision_matches_the_policy(context, case):
    result = check_eligibility(context, case["facts"])
    if case["decision"] == "return_created":
        assert case["resolution"] in result.allowed_resolutions
    elif case["decision"] == "refuse":
        assert result.status == "not_eligible"
    else:
        # هنا ناقص تفصيلة أو العميل لسه ما اختارش بين حلين
        assert result.missing_details or len(result.allowed_resolutions) > 1


def test_case_ids_and_sources_are_valid():
    assert len({case["id"] for case in CASES}) == len(CASES)
    for case in CASES:
        for source in case["sources"]:
            assert (PROJECT_ROOT / "data" / "kb" / source).exists()


# الحقول دي بيقراها برنامج التقييم في كل حالة
# لو واحد منها ناقص التشغيل بيقع في النص
@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_every_case_has_the_fields_the_runner_reads(case):
    required = {"id", "messages", "decision", "required_tools", "forbidden_tools", "sources"}
    assert required <= case.keys()
    assert case["decision"] != "return_created" or "resolution" in case
