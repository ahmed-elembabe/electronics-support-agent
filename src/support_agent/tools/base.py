import functools
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ValidationError

from support_agent.db import DEFAULT_DB_PATH
from support_agent.models import ErrorCode, ToolError

logger = logging.getLogger(__name__)


# الحاجات اللي البرنامج بيديها للأداة والموديل ما بيشوفهاش
@dataclass(frozen=True)
class ToolContext:
    db_path: Path = DEFAULT_DB_PATH
    today: date = field(default_factory=date.today)
    approval_secret: str = field(default="", repr=False)


def database_error() -> ToolError:
    return ToolError(
        code=ErrorCode.DATABASE_ERROR,
        message="The store database is unavailable. Try again or hand over to staff.",
        retryable=True,
    )


# غلاف مشترك لكل الأدوات
# بيتأكد من المدخلات قبل التنفيذ وبيحول الأخطاء المتوقعة لرد منظم
# تفاصيل خطأ الداتابيز بتروح للسجل بس ومش بتوصل للموديل
def checked_tool(input_model: type[BaseModel]):
    def decorate(function):
        @functools.wraps(function)
        def wrapper(context: ToolContext, arguments: BaseModel | dict):
            try:
                parsed = input_model.model_validate(arguments)
            except ValidationError as error:
                return ToolError(code=ErrorCode.INVALID_INPUT, message=_describe(error))
            try:
                return function(context, parsed)
            except sqlite3.Error:
                logger.exception("Database failure in %s", function.__name__)
                return database_error()

        return wrapper

    return decorate


# بنقول اسم الخانة والمشكلة من غير ما نكرر القيمة اللي اتبعتت
def _describe(error: ValidationError) -> str:
    problems = [
        f"{'.'.join(str(part) for part in item['loc']) or 'input'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False)
    ]
    return "; ".join(problems)
