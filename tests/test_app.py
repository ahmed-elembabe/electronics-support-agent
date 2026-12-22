from datetime import date

import pytest
from fake_model import FakeModel, call, final
from streamlit.testing.v1 import AppTest

from support_agent.db import PROJECT_ROOT
from support_agent.seed import seed
from support_agent.settings import Settings
from support_agent.tools import lookup_order

RETURN = {
    "order_id": 1042,
    "sku": "HDP-WAVE",
    "reason": "damaged_in_delivery",
    "resolution": "refund",
    "customer_statement": "Arrived broken.",
}


# بنشغل الشاشة نفسها بموديل مزيف وداتابيز مؤقتة
@pytest.fixture
def app(context, monkeypatch):
    model = FakeModel(script=[call("create_return_request", **RETURN), final("return_created")])
    seed(context.db_path, date.today())
    monkeypatch.setattr("support_agent.db.DEFAULT_DB_PATH", context.db_path)
    monkeypatch.setattr("support_agent.rag.index.index_exists", lambda folder: True)
    monkeypatch.setattr("support_agent.llm.build_models", lambda settings: [model])
    monkeypatch.setattr("support_agent.settings.Settings", lambda: Settings(_env_file=None))
    return AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()


def test_nothing_is_saved_before_the_staff_button(app, context):
    app.chat_input[0].set_value("My headphones arrived broken.").run()
    assert not app.exception
    assert not lookup_order(context, {"order_id": 1042}).items[0].has_return_request
    assert app.chat_input[0].disabled

    next(button for button in app.button if button.label == "Approve").click().run()
    assert not app.exception
    assert lookup_order(context, {"order_id": 1042}).items[0].has_return_request
