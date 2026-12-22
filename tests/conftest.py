import sys
import types
from datetime import date

import pytest

sys.modules.setdefault(
    "support_agent.rag", types.SimpleNamespace(search_store_documents=lambda query: None)
)

from support_agent.seed import seed
from support_agent.tools import ToolContext

TODAY = date(2027, 1, 15)
SECRET = "test-secret"


# كل اختبار بياخد داتابيز جديدة لوحده ويوم ثابت
@pytest.fixture
def context(tmp_path):
    db_path = tmp_path / "store.db"
    seed(db_path, TODAY)
    return ToolContext(db_path=db_path, today=TODAY, approval_secret=SECRET)


# مسار مفيهوش داتابيز عشان نجرب عطل الاتصال
@pytest.fixture
def broken_context(tmp_path):
    return ToolContext(db_path=tmp_path / "missing.db", today=TODAY, approval_secret=SECRET)
