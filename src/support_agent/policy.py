# كل أرقام سياسات المتجر في الملف ده بس
# ملفات المتجر لازم تقول نفس الأرقام وفيه اختبار بيتأكد من ده
# tests/test_documents.py

import calendar
from datetime import date

# المدد دي بتتحسب من يوم الاستلام واليوم الأخير نفسه مسموح
RETURN_WINDOW_DAYS = 14
DAMAGE_REPORT_DAYS = 7
FAULTY_EXCHANGE_DAYS = 14

WARRANTY_MONTHS = {
    "laptop": 24,
    "phone": 12,
    "headphones": 12,
    "smartwatch": 12,
    "earbuds": 6,
    "charger": 6,
    "gift_card": 0,
}

# الأصناف دي ما ترجعش لو العميل غير رأيه بس
# لكن لو وصلت مكسورة أو غلط أو فيها عيب حقه محفوظ
NON_RETURNABLE_CATEGORIES = frozenset({"earbuds", "gift_card"})

# المدد دي للعرض في ملفات المتجر ومفيش أداة بتحسب بيها
DELIVERY_BUSINESS_DAYS = 4
REFUND_BUSINESS_DAYS = 5
REPLACEMENT_BUSINESS_DAYS = 3
REPAIR_BUSINESS_DAYS = 15

# طلب الاسترجاع اللي مستني موافقة الموظف بيبطل بعد المدة دي
DRAFT_VALID_DAYS = 3


# بتزود شهور على تاريخ
# لو اليوم مش موجود في الشهر الجديد بتاخد آخر يوم فيه
def add_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year = start.year + index // 12
    month = index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start.day, last_day))
