import secrets
from datetime import date

import streamlit as st

from support_agent.agent import SupportChat
from support_agent.db import DEFAULT_DB_PATH
from support_agent.llm import build_models
from support_agent.rag.index import index_exists
from support_agent.rag.settings import INDEX_DIR
from support_agent.seed import seed
from support_agent.settings import Settings
from support_agent.tools import ToolContext

STAFF_ID = "staff-01"
EXAMPLES = [
    "My headphones from order 1042 arrived broken. I want my money back.",
    "I changed my mind about the laptop in order 1043. I want to return it.",
    "I no longer want the phone from order 1044. It is still sealed. Can I get a refund?",
    "How long is the warranty on laptops?",
]
DECISIONS = {
    "return_created": "Return request saved",
    "ask_customer": "Waiting for the customer",
    "refuse": "Request refused",
    "answer": "Question answered",
    "handover_to_staff": "Handed over to staff",
}


# المفتاح السري بيتعمل جديد لكل محادثة وعمره ما بيظهر للموديل
def new_chat() -> None:
    if not DEFAULT_DB_PATH.exists():
        seed(DEFAULT_DB_PATH, date.today())
    context = ToolContext(db_path=DEFAULT_DB_PATH, approval_secret=secrets.token_hex(32))
    st.session_state.chat = SupportChat(context, Settings(), build_models)
    # الشاشة بتترسم من الأول مع كل ضغطة فبنحتفظ بكل اللي اتقال
    st.session_state.history = []


def show_turn(turn) -> None:
    with st.chat_message("assistant"):
        if turn.steps:
            with st.expander(f"Agent steps ({len(turn.steps)})"):
                for step in turn.steps:
                    st.markdown(f"**{step.kind}**: `{step.name}`")
                    st.json(step.content, expanded=False)
        if turn.pending:
            st.write("A return request is ready and needs a staff decision.")
        if turn.reply:
            st.markdown(turn.reply.message)
            sources = ", ".join(turn.reply.sources) or "none"
            st.caption(f"{DECISIONS[turn.reply.decision]} | Sources: {sources}")
        if turn.error:
            st.error(f"The model or the tools failed ({turn.error}).")


# الجزء ده للموظف بس والعميل ما يقدرش يوافق من المحادثة
def show_staff_panel(draft) -> None:
    with st.container(border=True):
        st.subheader("Staff review")
        st.write(f"Order {draft.order_id}: {draft.quantity} x {draft.product_name}")
        st.write(f"Reason: {draft.reason.value.replace('_', ' ')}")
        st.write(f"Resolution: {draft.resolution.value}")
        st.write(f"Amount to refund: {draft.refund_amount_egp:,} EGP")
        st.text(f"Customer: {draft.customer_statement}")
        note = st.text_input("Note for a rejection")
        approve, reject = st.columns(2)
        if approve.button("Approve", type="primary", width="stretch"):
            decide(approved=True)
        if reject.button("Reject", width="stretch"):
            decide(approved=False, note=note)


def decide(approved: bool, note: str = "") -> None:
    with st.spinner("Working..."):
        turn = st.session_state.chat.decide(approved, STAFF_ID, note)
    st.session_state.history.append(turn)
    st.rerun()


st.set_page_config(page_title="Electronics Support Agent", layout="wide")
st.title("Electronics Support Agent")

try:
    build_models(Settings())
except RuntimeError as error:
    st.error(str(error))
    st.stop()
if not index_exists(INDEX_DIR):
    st.error("The document index is missing. Run: uv run python -m support_agent.rag")
    st.stop()

if "chat" not in st.session_state:
    new_chat()

with st.sidebar:
    if st.button("New conversation", width="stretch"):
        new_chat()
        st.rerun()
    if st.button("Reset store data", width="stretch"):
        seed(DEFAULT_DB_PATH, date.today())
        new_chat()
        st.rerun()
    st.subheader("Try a message")
    example = None
    for text in EXAMPLES:
        if st.button(text, width="stretch", disabled=st.session_state.chat.pending is not None):
            example = text

for item in st.session_state.history:
    if isinstance(item, str):
        with st.chat_message("user"):
            st.text(item)
    else:
        show_turn(item)

pending = st.session_state.chat.pending
if pending:
    show_staff_panel(pending)

typed = st.chat_input("Write a message", disabled=pending is not None)
message = typed or example
if message:
    st.session_state.history.append(message)
    with st.chat_message("user"):
        st.text(message)
    with st.spinner("Working..."):
        turn = st.session_state.chat.send(message)
    st.session_state.history.append(turn)
    st.rerun()
