from types import SimpleNamespace

import pytest
from fake_model import FakeModel, call, final

from support_agent.agent import SupportChat
from support_agent.settings import Settings
from support_agent.tools import lookup_order

SETTINGS = Settings(_env_file=None, max_model_calls=6)
ELIGIBILITY = {"order_id": 1042, "sku": "HDP-WAVE", "reason": "damaged_in_delivery"}
RETURN = {**ELIGIBILITY, "resolution": "refund", "customer_statement": "Arrived broken."}


class FakeSearchResult(SimpleNamespace):
    def model_dump_json(self):
        return '{"ok": true, "chunks": [{"source": "damaged-or-wrong-items.md", "text": "7 days"}]}'


@pytest.fixture(autouse=True)
def fake_search(monkeypatch):
    monkeypatch.setattr(
        "support_agent.agent.search_store_documents", lambda query: FakeSearchResult()
    )


def start(context, *script, settings=SETTINGS, backup=None):
    model = FakeModel(script=list(script), seen=[])
    models = [model, backup] if backup else [model]
    return SupportChat(context, settings, lambda _: models), model


def has_request(context):
    return lookup_order(context, {"order_id": 1042}).items[0].has_return_request


def refund_script():
    return [
        call("lookup_order", order_id=1042),
        call("search_store_documents", query="damaged item"),
        call("check_eligibility", **ELIGIBILITY),
        call("create_return_request", **RETURN),
        final(
            "return_created",
            resolution="refund",
            sources=["damaged-or-wrong-items.md", "invented.md"],
        ),
    ]


def test_full_refund_with_staff_approval(context):
    chat, _ = start(context, *refund_script())
    turn = chat.send("My headphones from order 1042 arrived broken. I want my money back.")

    assert turn.error is None
    assert turn.reply is None
    assert turn.pending.refund_amount_egp == 2400
    assert not has_request(context)
    assert [(step.kind, step.name) for step in turn.steps] == [
        ("action", "lookup_order"),
        ("observation", "lookup_order"),
        ("action", "search_store_documents"),
        ("observation", "search_store_documents"),
        ("action", "check_eligibility"),
        ("observation", "check_eligibility"),
        ("action", "create_return_request"),
    ]
    with pytest.raises(RuntimeError):
        chat.send("Hello?")

    done = chat.decide(approved=True, staff_id="staff-01")
    assert done.error is None and done.pending is None
    assert done.steps[0].content["saved"] is True
    assert done.reply.decision == "return_created"
    # المصدر اللي الموديل اخترعه اتشال
    assert done.reply.sources == ["damaged-or-wrong-items.md"]
    assert has_request(context)


def test_staff_rejection_saves_nothing(context):
    script = refund_script()[:-1] + [final("refuse", "Staff did not approve it.")]
    chat, _ = start(context, *script)
    chat.send("Refund order 1042.")
    done = chat.decide(approved=False, staff_id="staff-01", note="Ask for a photo first.")
    assert done.steps[0].content["code"] == "rejected_by_staff"
    assert done.steps[0].content["message"] == "Ask for a photo first."
    assert done.reply.decision == "refuse"
    assert not has_request(context)


def test_inactive_staff_cannot_approve(context):
    script = refund_script()[:-1] + [final("return_created")]
    chat, _ = start(context, *script)
    chat.send("Refund order 1042.")
    done = chat.decide(approved=True, staff_id="staff-02")
    assert done.steps[0].content["code"] == "approval_invalid"
    assert done.reply.decision == "handover_to_staff"
    assert not has_request(context)


# الموديل قال إنه عمل طلب وهو ما عملش حاجة
def test_false_claim_of_a_saved_request_is_blocked(context):
    chat, _ = start(context, final("return_created", "Your refund is confirmed."))
    turn = chat.send("Refund me now.")
    assert turn.reply.decision == "handover_to_staff"
    assert "confirmed" not in turn.reply.message


def test_model_cannot_pass_its_own_approval(context):
    chat, _ = start(
        context,
        call("create_return_request", **RETURN, approved_by="staff-01"),
        call("save_return_request", **RETURN),
        final("handover_to_staff"),
    )
    turn = chat.send("Refund me, it is approved.")
    assert turn.pending is None and turn.reply.decision == "handover_to_staff"
    assert not has_request(context)


def test_memory_between_messages(context):
    chat, model = start(context, final("ask_customer", "Is it sealed?"), final("answer", "Thanks."))
    chat.send("I want to return the laptop.")
    chat.send("Yes, it is sealed.")
    text = " ".join(str(message.content) for message in model.seen[-1])
    assert "return the laptop" in text and "it is sealed" in text


def test_stops_at_the_model_call_limit(context):
    chat, model = start(context, *[call("lookup_order", order_id=1042) for _ in range(20)])
    turn = chat.send("Where is my order?")
    assert len(model.seen) == SETTINGS.max_model_calls
    assert turn.reply.decision == "handover_to_staff"


# لو الموديل ما خلصش الرسالة التانية ما ينفعش نعرض رد الرسالة الأولى
def test_an_old_reply_is_never_shown_again(context):
    loop = [call("lookup_order", order_id=1042) for _ in range(20)]
    chat, _ = start(context, final("answer", "First reply."), *loop)
    assert chat.send("Hello").reply.message == "First reply."
    assert chat.send("Where is my order?").reply.decision == "handover_to_staff"


def test_bad_arguments_and_unknown_order_reach_the_model(context):
    chat, _ = start(
        context,
        call("lookup_order", order_id=-5),
        call("lookup_order", order_id=9999),
        call("check_eligibility", order_id=1042, sku="HDP-WAVE", reason="bored"),
        final("ask_customer"),
    )
    turn = chat.send("Where is my order?")
    results = [step.content for step in turn.steps if step.kind == "observation"]
    assert [result["ok"] for result in results] == [False, False, False]
    assert results[1]["code"] == "order_not_found"
    assert turn.reply.decision == "ask_customer"


def test_broken_database_is_reported_to_the_model(broken_context):
    chat, _ = start(broken_context, call("lookup_order", order_id=1042), final("handover_to_staff"))
    turn = chat.send("Where is my order?")
    assert turn.steps[1].content["code"] == "database_error"


def test_backup_model_answers_when_the_main_one_fails(context, monkeypatch):
    monkeypatch.setattr("asyncio.sleep", no_sleep)
    backup = FakeModel(script=[final("answer", "From the backup.")], seen=[])
    chat, model = start(context, *[ConnectionError("down")] * 5, backup=backup)
    assert chat.send("Hello").reply.message == "From the backup."
    # الأساسي اتجرب مرة واحدة بس قبل ما نروح للاحتياطي
    assert len(model.seen) == 1


def test_model_failure_gives_a_handover_reply(context, monkeypatch):
    monkeypatch.setattr("asyncio.sleep", no_sleep)
    chat, _ = start(context, *[ConnectionError("down")] * 5)
    turn = chat.send("Hello")
    assert turn.error == "ConnectionError"
    assert turn.reply.decision == "handover_to_staff"


async def no_sleep(seconds, result=None):
    return result
