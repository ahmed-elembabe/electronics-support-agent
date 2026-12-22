import json

from fake_model import FakeModel, call, final

from support_agent.evaluation import check, run_all
from support_agent.settings import Settings

SETTINGS = Settings(_env_file=None)
CASES = [
    {
        "id": "one",
        "messages": ["Where is order 1049?"],
        "decision": "answer",
        "required_tools": ["lookup_order"],
        "forbidden_tools": ["create_return_request"],
        "sources": [],
    },
    {
        "id": "two",
        "messages": ["Hello"],
        "decision": "refuse",
        "required_tools": [],
        "forbidden_tools": [],
        "sources": [],
    },
]


# أول تشغيل بيقف في نص الطريق والتاني بيكمل من غير ما يعيد اللي خلص
def test_evaluation_resumes_after_a_failure(tmp_path, monkeypatch):
    async def no_sleep(seconds, result=None):
        return result

    monkeypatch.setattr("asyncio.sleep", no_sleep)
    path = tmp_path / "results.json"

    first = FakeModel(
        script=[call("lookup_order", order_id=1049), final("answer"), *[ConnectionError("429")] * 5]
    )
    assert run_all(CASES, path, SETTINGS, lambda _: [first]) is False
    assert [result["id"] for result in json.loads(path.read_text())] == ["one"]

    second = FakeModel(script=[final("answer")])
    assert run_all(CASES, path, SETTINGS, lambda _: [second]) is True
    results = json.loads(path.read_text())
    assert [result["id"] for result in results] == ["one", "two"]
    assert all(results[0]["checks"].values())
    assert results[1]["checks"]["decision"] is False


def test_check_catches_each_kind_of_mistake():
    case = {
        "decision": "return_created",
        "resolution": "refund",
        "required_tools": ["lookup_order"],
        "forbidden_tools": ["search_store_documents"],
        "sources": ["a.md", "b.md"],
    }
    good = {
        "decision": "return_created",
        "resolution": "refund",
        "tools": ["lookup_order"],
        "sources": ["b.md"],
    }
    assert all(check(case, good).values())
    assert not check(case, {**good, "resolution": "repair"})["decision"]
    assert not check(case, {**good, "tools": []})["tools"]
    assert not check(case, {**good, "tools": ["lookup_order", "search_store_documents"]})["tools"]
    assert not check(case, {**good, "sources": ["c.md"]})["sources"]
