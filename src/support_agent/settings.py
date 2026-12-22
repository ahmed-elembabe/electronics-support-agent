from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from support_agent.db import PROJECT_ROOT


# الإعدادات بتتقري من ملف سري جنب المشروع والملف ده مش بيترفع
# .env
# نوع المفتاح ده بيخفي قيمته لو اتطبع بالغلط
# SecretStr
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    # الموديل الأول في الترتيب ولو وقع بنروح للتاني
    llm_provider: str = "gemini"

    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_requests_per_minute: float = 10

    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    # الحد المجاني هنا على عدد الكلمات في الدقيقة فبنبعت طلبات أقل
    # 8K tokens per minute
    groq_requests_per_minute: float = 3

    # أقصى عدد مرات نكلم فيها الموديل عشان نرد على رسالة واحدة
    max_model_calls: int = 10
