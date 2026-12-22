import argparse
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from support_agent.db import DEFAULT_DB_PATH, connect

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# كل البيانات هنا وهمية
CUSTOMERS = [
    (1, "Test Customer One", "customer1@example.com", "000-0001"),
    (2, "Test Customer Two", "customer2@example.com", "000-0002"),
    (3, "Test Customer Three", "customer3@example.com", "000-0003"),
    (4, "Test Customer Four", "customer4@example.com", "000-0004"),
]

PRODUCTS = [
    ("LAP-AERO14", "AeroBook 14 Laptop", "laptop", 32000),
    ("PHN-NOVA5", "Nova 5 Phone", "phone", 14500),
    ("HDP-WAVE", "Wave Over-Ear Headphones", "headphones", 2400),
    ("EAR-MINI", "Mini Wireless Earbuds", "earbuds", 1300),
    ("WCH-PULSE", "Pulse Smartwatch", "smartwatch", 3800),
    ("CHR-65W", "65W USB-C Charger", "charger", 650),
    ("GFT-500", "500 EGP Gift Card", "gift_card", 500),
]

STAFF = [
    ("staff-01", "Test Staff Active", 1),
    ("staff-02", "Test Staff Inactive", 0),
]

# كل أوردر معاه من كام يوم اتطلب ومن كام يوم وصل
# بكده الحالات بتفضل صح مهما كان يوم التشغيل
# id, customer, status, ordered days ago, delivered days ago, items
ORDERS = [
    # الأوردر الأساسي في العرض وصل من قريب والعميل بيقول إنه مكسور
    (1042, 1, "delivered", 6, 3, [("HDP-WAVE", 1)]),
    # آخر يوم في مدة الاسترجاع
    (1043, 2, "delivered", 17, 14, [("LAP-AERO14", 1)]),
    # أول يوم بعد مدة الاسترجاع
    (1044, 3, "delivered", 18, 15, [("PHN-NOVA5", 1)]),
    # آخر يوم للإبلاغ عن الكسر
    (1045, 4, "delivered", 10, 7, [("HDP-WAVE", 1)]),
    # أول يوم بعد مدة الإبلاغ عن الكسر
    (1046, 1, "delivered", 11, 8, [("WCH-PULSE", 1)]),
    # الضمان خلص
    (1047, 2, "delivered", 203, 200, [("CHR-65W", 1)]),
    # الضمان لسه شغال
    (1048, 3, "delivered", 403, 400, [("LAP-AERO14", 1)]),
    # لسه ما وصلش
    (1049, 4, "shipped", 2, None, [("PHN-NOVA5", 1)]),
    (1050, 1, "processing", 0, None, [("WCH-PULSE", 1)]),
    # أصناف ما ترجعش لو العميل غير رأيه
    (1051, 2, "delivered", 8, 5, [("EAR-MINI", 1)]),
    (1052, 3, "delivered", 2, 2, [("GFT-500", 1)]),
    # ليه طلب استرجاع محفوظ قبل كده
    (1053, 4, "delivered", 13, 10, [("HDP-WAVE", 1)]),
    # فيه أكتر من منتج
    (1054, 1, "delivered", 9, 6, [("LAP-AERO14", 1), ("CHR-65W", 2)]),
    (1055, 2, "cancelled", 20, None, [("PHN-NOVA5", 1)]),
]


# بتبني الداتابيز من الأول وبتمسح القديمة
# اليوم بيتبعت من بره عشان الاختبارات تدي نفس النتيجة كل مرة
def seed(db_path: Path, today: date) -> None:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    db_path.touch()

    with connect(db_path) as connection:
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        connection.execute("BEGIN")
        _insert_all(connection, today)
        connection.execute("COMMIT")


def _insert_all(connection: sqlite3.Connection, today: date) -> None:
    def days_ago(days: int | None) -> str | None:
        return None if days is None else (today - timedelta(days=days)).isoformat()

    connection.executemany("INSERT INTO customers VALUES (?, ?, ?, ?)", CUSTOMERS)
    connection.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", PRODUCTS)
    connection.executemany("INSERT INTO staff VALUES (?, ?, ?)", STAFF)

    prices = {sku: price for sku, _, _, price in PRODUCTS}
    for order_id, customer_id, status, ordered, delivered, items in ORDERS:
        connection.execute(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
            (order_id, customer_id, status, days_ago(ordered), days_ago(delivered)),
        )
        connection.executemany(
            "INSERT INTO order_items VALUES (?, ?, ?, ?)",
            [(order_id, sku, quantity, prices[sku]) for sku, quantity in items],
        )

    connection.execute(
        """
        INSERT INTO return_requests (
            order_id, sku, reason, resolution, refund_amount_egp,
            customer_statement, requested_on, approved_by, approved_on
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1053,
            "HDP-WAVE",
            "change_of_mind",
            "refund",
            prices["HDP-WAVE"],
            "I changed my mind, the box is still sealed.",
            days_ago(4),
            "staff-01",
            days_ago(4),
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild the demo store database.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    seed(args.db, args.today)
    print(f"Seeded {len(ORDERS)} orders into {args.db} (today = {args.today})")


if __name__ == "__main__":
    main()
