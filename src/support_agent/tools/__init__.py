from support_agent.tools.base import ToolContext
from support_agent.tools.eligibility import check_eligibility
from support_agent.tools.order_lookup import lookup_order
from support_agent.tools.return_request import prepare_return_request

# دي كل الأدوات اللي الموديل مسموح له يستخدمها
# حفظ الطلب مش هنا عن قصد لأنه محتاج موافقة موظف
# save_return_request
MODEL_TOOLS = (lookup_order, check_eligibility, prepare_return_request)

__all__ = [
    "MODEL_TOOLS",
    "ToolContext",
    "check_eligibility",
    "lookup_order",
    "prepare_return_request",
]
