from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult


# موديل مزيف بيقول ردود إحنا كاتبينها بالترتيب
# بيختبر الكود اللي حوالين الموديل ومش بيقول أي حاجة عن ذكاء الموديل
class FakeModel(BaseChatModel):
    script: list
    seen: list = []

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.seen.append(messages)
        answer = self.script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return ChatResult(generations=[ChatGeneration(message=answer)])


def call(name: str, **arguments) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": arguments, "id": f"id-{name}"}])


def final(decision: str, message: str = "Done.", **extra) -> AIMessage:
    return call("AgentReply", decision=decision, message=message, **extra)
