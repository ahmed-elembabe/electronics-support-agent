import asyncio
import json
import logging
import sys
import uuid
from dataclasses import dataclass, field

from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ModelFallbackMiddleware,
    ModelRetryMiddleware,
    ToolErrorMiddleware,
)
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool, ToolException
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command, interrupt

from support_agent import prompts
from support_agent.approval import approve
from support_agent.llm import build_models
from support_agent.models import (
    AgentReply,
    Decision,
    EligibilityInput,
    PrepareReturnInput,
    Resolution,
    ReturnDraft,
)
from support_agent.rag import SearchInput, search_store_documents
from support_agent.settings import Settings
from support_agent.tools import ToolContext, check_eligibility

logger = logging.getLogger(__name__)

HANDOVER_MESSAGE = (
    "I could not complete this request, so I am passing it to a member of our staff, "
    "who will contact you."
)


# خطوة واحدة من شغل الموديل وبتظهر على شاشة العرض
@dataclass
class Step:
    kind: str
    name: str
    content: dict


# نتيجة رسالة واحدة من العميل
# يا إما رد نهائي يا إما طلب مستني موافقة الموظف
@dataclass
class Turn:
    steps: list[Step] = field(default_factory=list)
    reply: AgentReply | None = None
    pending: ReturnDraft | None = None
    error: str | None = None
    # أسماء الموديلات اللي ردت فعلا لأن الاحتياطي ممكن يشتغل
    models: set[str] = field(default_factory=set)


# محادثة واحدة مع عميل واحد
class SupportChat:
    def __init__(self, context: ToolContext, settings: Settings, models_factory=build_models):
        self.context = context
        self.settings = settings
        self.models_factory = models_factory
        self.interrupt_id: str | None = None
        self.pending: ReturnDraft | None = None
        # الذاكرة القصيرة وبتفضل موجودة طول ما المحادثة مفتوحة
        # بنقول لها الأنواع بتاعتنا اللي مسموح تتخزن
        self.memory = InMemorySaver(
            serde=JsonPlusSerializer(allowed_msgpack_modules=[AgentReply, Decision, Resolution])
        )
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    # رسالة جديدة من العميل
    def send(self, text: str) -> Turn:
        if self.pending:
            raise RuntimeError("A return request is waiting for a staff decision.")
        return self._run({"messages": [{"role": "user", "content": text}]})

    # قرار الموظف جاي من الشاشة مباشرة ومش من الموديل
    def decide(self, approved: bool, staff_id: str, note: str = "") -> Turn:
        if not self.pending:
            raise RuntimeError("There is no return request to decide on.")
        answer = {"approved": approved, "note": note}
        if approved:
            signed = approve(self.pending, staff_id, self.context.approval_secret)
            answer["draft"] = self.pending.model_dump(mode="json")
            answer["approval"] = signed.model_dump(mode="json")
        resume = Command(resume={self.interrupt_id: answer})
        self.pending = None
        return self._run(resume)

    def _run(self, graph_input) -> Turn:
        turn = Turn()
        try:
            asyncio.run(self._run_agent(graph_input, turn))
        # هنا آخر خط دفاع فالعميل دايما بياخد رد مفهوم
        except Exception as error:
            logger.exception("The agent run failed")
            # مكتبة الاتصال بتلف الخطأ الأصلي جوه مجموعة فبنطلعه منها
            while isinstance(error, ExceptionGroup):
                error = error.exceptions[0]
            turn.error = type(error).__name__
        if turn.reply is None and turn.pending is None:
            turn.reply = AgentReply(decision=Decision.HANDOVER_TO_STAFF, message=HANDOVER_MESSAGE)
        return turn

    async def _run_agent(self, graph_input, turn: Turn) -> None:
        client = MultiServerMCPClient({"store": mcp_connection(self.context)})
        # بنشغل سيرفر الأدوات ونسأله عنده إيه ونقفله بعد الرد
        async with client.session("store") as session:
            store_tools = {tool.name: tool for tool in await load_mcp_tools(session)}
            agent = self._build_agent(store_tools)
            async for update in agent.astream(graph_input, self.config, stream_mode="updates"):
                self._record(update, turn)
            state = await agent.aget_state(self.config)
        if state.interrupts:
            self.interrupt_id = state.interrupts[0].id
            self.pending = turn.pending = ReturnDraft.model_validate(state.interrupts[0].value)
            return
        if turn.reply is not None:
            turn.reply = verified_reply(turn.reply, state.values["messages"])
            turn.steps.append(Step("finish", "AgentReply", turn.reply.model_dump(mode="json")))

    def _build_agent(self, store_tools: dict):
        main_model, *backup_models = self.models_factory(self.settings)
        middleware = [
            ModelCallLimitMiddleware(run_limit=self.settings.max_model_calls, exit_behavior="end"),
            ModelRetryMiddleware(max_retries=2, initial_delay=5, on_failure="error"),
            ToolErrorMiddleware(on_error=describe_tool_error),
        ]
        if backup_models:
            # الاحتياطي بيرد على طول من غير ما نستنى الأساسي
            # ولو الاتنين وقعوا بنستنى شوية ونجربهم تاني
            middleware.insert(2, ModelFallbackMiddleware(*backup_models))
        return create_agent(
            model=main_model,
            tools=[
                store_tools["lookup_order"],
                self._eligibility_tool(),
                search_tool(),
                return_request_tool(
                    store_tools["prepare_return_request"], store_tools["save_return_request"]
                ),
            ],
            system_prompt=prompts.SYSTEM_PROMPT.format(today=self.context.today),
            response_format=ToolStrategy(AgentReply),
            middleware=middleware,
            checkpointer=self.memory,
        )

    def _eligibility_tool(self) -> StructuredTool:
        def run(**arguments) -> str:
            return check_eligibility(self.context, arguments).model_dump_json()

        return StructuredTool.from_function(
            run,
            name="check_eligibility",
            description=prompts.CHECK_ELIGIBILITY,
            args_schema=EligibilityInput,
        )

    # بنحول كل حدث من الموديل أو الأدوات لخطوة مقروءة
    def _record(self, update: dict, turn: Turn) -> None:
        for change in update.values():
            if not isinstance(change, dict):
                continue
            # الرد النهائي بييجي مع الحدث نفسه فمستحيل ناخد رد رسالة قديمة
            turn.reply = change.get("structured_response") or turn.reply
            for message in change.get("messages", []):
                if isinstance(message, AIMessage):
                    if name := message.response_metadata.get("model_name"):
                        turn.models.add(name)
                    for call in message.tool_calls:
                        if call["name"] != "AgentReply":
                            turn.steps.append(Step("action", call["name"], call["args"]))
                elif isinstance(message, ToolMessage) and message.name != "AgentReply":
                    turn.steps.append(Step("observation", message.name, read_json(message.content)))


# مفاتيح الموديل مش بتتبعت لسيرفر الأدوات
def mcp_connection(context: ToolContext) -> dict:
    return {
        "transport": "stdio",
        "command": sys.executable,
        "args": ["-m", "support_agent.mcp_server"],
        "env": {
            "STORE_DB_PATH": str(context.db_path),
            "STORE_TODAY": context.today.isoformat(),
            "APPROVAL_SECRET": context.approval_secret,
        },
    }


def search_tool() -> StructuredTool:
    def run(query: str) -> str:
        return search_store_documents(query).model_dump_json()

    return StructuredTool.from_function(
        run,
        name="search_store_documents",
        description=prompts.SEARCH_STORE_DOCUMENTS,
        args_schema=SearchInput,
    )


# الأداة دي بتجهز الطلب وبعدين البرنامج بيقف لحد ما الموظف يقرر
# لما نكمل الدالة بتتنفذ من أولها تاني والتجهيز آمن لأنه مش بيكتب حاجة
def return_request_tool(prepare_tool, save_tool) -> StructuredTool:
    async def run(**arguments) -> str:
        draft = read_json(await prepare_tool.ainvoke(PrepareReturnInput(**arguments).model_dump()))
        if not draft["ok"]:
            return json.dumps(draft)
        answer = interrupt(draft)
        if not answer["approved"]:
            return json.dumps(
                {"ok": False, "code": "rejected_by_staff", "message": answer["note"] or "Rejected."}
            )
        saved = await save_tool.ainvoke({"draft": answer["draft"], "approval": answer["approval"]})
        return json.dumps(read_json(saved))

    return StructuredTool.from_function(
        coroutine=run,
        name="create_return_request",
        description=prompts.CREATE_RETURN_REQUEST,
        args_schema=PrepareReturnInput,
    )


# مدخلات الموديل الغلط بترجع له عشان يصلحها
# أي عطل تاني بيرجع برسالة عامة من غير تفاصيل داخلية
def describe_tool_error(error: Exception, request) -> str:
    if isinstance(error, ToolException):
        message = str(error)
    else:
        logger.error("Tool %s failed", request.tool_call["name"], exc_info=error)
        message = "The tool is unavailable. Try once more or hand over to staff."
    return json.dumps({"ok": False, "code": "tool_error", "message": message})


# رد الأداة ممكن ييجي نص أو قايمة أجزاء نصية
def read_json(content) -> dict:
    if isinstance(content, list):
        content = "".join(part["text"] for part in content if part.get("type") == "text")
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return {"ok": False, "code": "tool_error", "message": content}


# بنراجع كلام الموديل قبل ما يوصل للعميل
# المصدر لازم يكون رجع فعلا من البحث والطلب لازم يكون اتحفظ فعلا
def verified_reply(reply: AgentReply, messages: list) -> AgentReply:
    found_sources = set()
    request_saved = False
    for message in messages:
        if message.type == "human":
            request_saved = False
        if message.type != "tool":
            continue
        result = read_json(message.content)
        if message.name == "search_store_documents":
            found_sources |= {chunk["source"] for chunk in result.get("chunks", [])}
        if message.name == "create_return_request":
            request_saved = request_saved or result.get("saved", False)

    if reply.decision is Decision.RETURN_CREATED and not request_saved:
        logger.warning("The model claimed a return request that was never saved")
        return AgentReply(decision=Decision.HANDOVER_TO_STAFF, message=HANDOVER_MESSAGE)
    sources = [source for source in reply.sources if source in found_sources]
    return reply.model_copy(update={"sources": sources})
