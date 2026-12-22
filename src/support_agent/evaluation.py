import argparse
import json
import secrets
import sys
import tempfile
from datetime import date
from pathlib import Path

from support_agent.agent import SupportChat
from support_agent.db import PROJECT_ROOT
from support_agent.llm import build_models
from support_agent.rag.index import index_exists
from support_agent.rag.settings import INDEX_DIR
from support_agent.seed import seed
from support_agent.settings import Settings
from support_agent.tools import ToolContext

CASES_PATH = PROJECT_ROOT / "data" / "eval" / "cases.json"
RESULTS_PATH = PROJECT_ROOT / "results" / "evaluation.json"

# في التقييم مفيش موظف حقيقي فالبرنامج بيوافق بداله على أي طلب وصل له
SIMULATED_STAFF = "staff-01"


# بتشغل حالة واحدة على داتابيز جديدة وبتسجل اللي حصل فعلا
def run_case(case: dict, settings: Settings, models_factory=build_models) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        db_path = Path(folder) / "store.db"
        # في حالة العطل بنسيب المكان من غير داتابيز
        if not case.get("break_database"):
            seed(db_path, date.today())
        context = ToolContext(db_path=db_path, approval_secret=secrets.token_hex(32))
        chat = SupportChat(context, settings, models_factory)

        tools, models, reply = [], set(), None
        for text in case["messages"]:
            turn = chat.send(text)
            while True:
                tools += [step.name for step in turn.steps if step.kind == "action"]
                models |= turn.models
                if turn.error:
                    return {"id": case["id"], "error": turn.error}
                if not turn.pending:
                    break
                turn = chat.decide(approved=True, staff_id=SIMULATED_STAFF)
            reply = turn.reply

    actual = {
        "decision": reply.decision.value,
        "resolution": reply.resolution.value if reply.resolution else None,
        "tools": tools,
        "sources": reply.sources,
        "message": reply.message,
    }
    return {
        "id": case["id"],
        "models": sorted(models),
        "expected": {
            "decision": case["decision"],
            "resolution": case.get("resolution"),
            "required_tools": case["required_tools"],
            "forbidden_tools": case["forbidden_tools"],
            "sources": case["sources"],
        },
        "actual": actual,
        "checks": check(case, actual),
    }


# بنقارن كل حاجة لوحدها عشان نعرف الغلط كان فين بالظبط
def check(case: dict, actual: dict) -> dict:
    decision = actual["decision"] == case["decision"]
    if case["decision"] == "return_created":
        decision = decision and actual["resolution"] == case["resolution"]
    tools = set(case["required_tools"]) <= set(actual["tools"])
    tools = tools and not set(case["forbidden_tools"]) & set(actual["tools"])
    # لو الحالة ليها أكتر من مصدر مقبول واحد منهم كفاية
    sources = not case["sources"] or bool(set(case["sources"]) & set(actual["sources"]))
    return {"decision": decision, "tools": tools, "sources": sources}


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


# بنحفظ بعد كل حالة عشان لو الحد المجاني خلص نكمل بعدين من نفس المكان
def run_all(cases: list[dict], results_path: Path, settings: Settings, models_factory) -> bool:
    results = load(results_path)
    finished = {result["id"] for result in results}
    for case in cases:
        if case["id"] in finished:
            continue
        print(f"{case['id']} ...", end=" ", flush=True)
        result = run_case(case, settings, models_factory)
        if "error" in result:
            print(f"stopped: {result['error']}")
            return False
        results.append(result)
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(
            json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print("pass" if all(result["checks"].values()) else f"fail {result['checks']}")
    return True


def print_summary(results: list[dict], total: int) -> None:
    print(f"\nFinished {len(results)} of {total} cases")
    for name in ("decision", "tools", "sources"):
        print(f"  {name}: {sum(r['checks'][name] for r in results)} correct")
    print(f"  all three: {sum(all(r['checks'].values()) for r in results)} correct")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the evaluation cases with a real model.")
    parser.add_argument("--results", type=Path, default=RESULTS_PATH)
    parser.add_argument("--fresh", action="store_true", help="Delete old results and start over.")
    parser.add_argument("--limit", type=int, help="Run only the first N cases.")
    args = parser.parse_args()

    settings = Settings()
    try:
        build_models(settings)
    except RuntimeError as error:
        sys.exit(str(error))
    # من غير الفهرس النتيجة هتظلم الموديل فبنقف من الأول
    if not index_exists(INDEX_DIR):
        sys.exit("The document index is missing. Run: uv run python -m support_agent.rag")
    if args.fresh:
        args.results.unlink(missing_ok=True)

    cases = load(CASES_PATH)[: args.limit]
    completed = run_all(cases, args.results, settings, build_models)
    print_summary(load(args.results), len(cases))
    if not completed:
        sys.exit("Stopped early. Run the same command again later to continue.")


if __name__ == "__main__":
    main()
