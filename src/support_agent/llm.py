from functools import lru_cache

from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from support_agent.settings import Settings


# بيوزع الطلبات على الدقيقة عشان ما نعديش الحد المجاني
# نسخة واحدة لكل شركة حتى لو الموديل اتبنى أكتر من مرة
@lru_cache
def _rate_limiter(provider: str, requests_per_minute: float) -> InMemoryRateLimiter:
    return InMemoryRateLimiter(
        requests_per_second=requests_per_minute / 60,
        # بعد فترة هدوء مسموح بكام طلب ورا بعض عشان العرض يبقى أسرع
        max_bucket_size=max(1, requests_per_minute // 3),
    )


# بترجع الموديلات اللي ليها مفتاح والأول هو الأساسي والباقي احتياطي
def build_models(settings: Settings) -> list[BaseChatModel]:
    models = {}
    if settings.gemini_api_key and settings.gemini_api_key.get_secret_value():
        models["gemini"] = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            api_key=settings.gemini_api_key,
            rate_limiter=_rate_limiter("gemini", settings.gemini_requests_per_minute),
            timeout=60,
            max_retries=1,
        )
    if settings.groq_api_key and settings.groq_api_key.get_secret_value():
        models["groq"] = ChatGroq(
            model=settings.groq_model,
            api_key=settings.groq_api_key,
            rate_limiter=_rate_limiter("groq", settings.groq_requests_per_minute),
            timeout=60,
            max_retries=2,
        )
    if not models:
        raise RuntimeError("No model key found. Set GEMINI_API_KEY or GROQ_API_KEY in .env.")
    return sorted(models.values(), key=lambda model: model is not models.get(settings.llm_provider))
