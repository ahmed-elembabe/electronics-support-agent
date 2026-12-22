import asyncio
from dataclasses import replace

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

from support_agent.agent import mcp_connection, read_json
from support_agent.approval import approve
from support_agent.models import ReturnDraft
from support_agent.tools import lookup_order

ARGUMENTS = {
    "order_id": 1042,
    "sku": "HDP-WAVE",
    "reason": "damaged_in_delivery",
    "resolution": "refund",
    "customer_statement": "Arrived broken.",
}


# بنشغل السيرفر الحقيقي كبرنامج منفصل ونكلمه زي أي عميل
def talk_to_server(context, conversation):
    async def run():
        client = MultiServerMCPClient({"store": mcp_connection(context)})
        async with client.session("store") as session:
            tools = {tool.name: tool for tool in await load_mcp_tools(session)}

            async def use(name, **arguments):
                return read_json(await tools[name].ainvoke(arguments))

            return await conversation(tools, use)

    return asyncio.run(run())


def test_server_exposes_three_tools_and_reads_orders(context):
    async def conversation(tools, use):
        return set(tools), await use("lookup_order", order_id=1042)

    names, order = talk_to_server(context, conversation)
    assert names == {"lookup_order", "prepare_return_request", "save_return_request"}
    assert order["status"] == "delivered"


def test_save_through_mcp_needs_a_real_signature(context):
    async def conversation(tools, use):
        draft = await use("prepare_return_request", **ARGUMENTS)
        forged = {"staff_id": "staff-01", "signature": "0" * 64}
        refused = await use("save_return_request", draft=draft, approval=forged)
        real = approve(ReturnDraft.model_validate(draft), "staff-01", context.approval_secret)
        saved = await use("save_return_request", draft=draft, approval=real.model_dump())
        return refused, saved

    refused, saved = talk_to_server(context, conversation)
    assert refused["code"] == "approval_invalid"
    assert saved["saved"] is True
    assert lookup_order(context, {"order_id": 1042}).items[0].has_return_request


def test_server_without_a_secret_saves_nothing(context):
    no_secret = replace(context, approval_secret="")

    async def conversation(tools, use):
        draft = await use("prepare_return_request", **ARGUMENTS)
        signed = approve(ReturnDraft.model_validate(draft), "staff-01", "")
        return await use("save_return_request", draft=draft, approval=signed.model_dump())

    assert talk_to_server(no_secret, conversation)["code"] == "approval_invalid"
