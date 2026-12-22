import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "store.db"


# بتفتح الداتابيز وتقفلها بعد كل استخدام
# لو الملف مش موجود بترجع خطأ ومش بتعمل ملف فاضي
# mode=rw
# الكود هو اللي بيبدأ المعاملة وينهيها بنفسه
# isolation_level=None
@contextmanager
def connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(
        f"{Path(db_path).resolve().as_uri()}?mode=rw", uri=True, isolation_level=None
    )
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection
    finally:
        connection.close()
