import csv
import time
from uuid import uuid4

import streamlit as st

from front import components as ui
from search import (
    REFUSAL, Reply, Search, SharedRateLimiter, admin_authenticated,
    admin_login_allowed, clean, is_personal_status_question, kb_path,
    mask_personal_data, official, rate_limit_allows, save_kb,
)

st.set_page_config(page_title="License Sahulat", page_icon=str(ui.LOGO), layout="wide")
ui.apply_styles()


@st.cache_resource(max_entries=2)
def load_index(data):
    return Search(data)


@st.cache_resource
def shared_limiter():
    return SharedRateLimiter()


path = kb_path()
try:
    data = path.read_bytes()
    index = load_index(data)
except (OSError, ValueError, csv.Error) as error:
    st.error(f"Check {path} or set LICENSE_KB_PATH to a valid organizer CSV. {error}")
    st.stop()

if st.session_state.get("kb") != data:
    st.session_state.kb = data
    st.session_state.chats = []
    st.session_state.active_chat_id = None
    st.session_state.request_times = []
    st.session_state.admin_failures = []


def new_chat():
    chat = {"id": uuid4().hex, "title": "New chat", "messages": []}
    st.session_state.chats.insert(0, chat)
    st.session_state.active_chat_id = chat["id"]
    st.session_state.pop("composer", None)
    st.session_state.pop("pending_question", None)


def open_chat(chat_id):
    st.session_state.active_chat_id = chat_id
    st.session_state.pop("composer", None)
    st.session_state.pop("pending_question", None)


def admin_page():
    st.subheader("Knowledge base editor")
    try:
        password = st.secrets["ADMIN_PASSWORD"]
    except (KeyError, FileNotFoundError):
        st.error("Configure ADMIN_PASSWORD in Streamlit secrets before using the admin page.")
        return
    if len(password) < 16:
        st.error("ADMIN_PASSWORD must be at least 16 characters long.")
        return
    now = time.monotonic()
    limiter = shared_limiter()
    local_allowed, recent = admin_login_allowed(st.session_state.admin_failures, now)
    if not local_allowed or not limiter.allowed("admin-failures", now, 5, 60):
        st.error("Too many failed attempts. Wait one minute before trying again.")
        return
    entered = st.text_input("Admin password", type="password")
    if not admin_authenticated(entered, password):
        if entered:
            st.session_state.admin_failures = recent + [now]
            limiter.record("admin-failures", now, 60)
            st.error("Password is incorrect.")
        return
    st.session_state.admin_failures = []
    rows = index.rows
    ids = [row["id"] for row in rows]
    selected = st.selectbox("Passage to edit, or add a new passage", ["New passage"] + ids)
    initial = next((row for row in rows if row["id"] == selected), {})
    with st.form("kb_editor"):
        values = {
            "id": st.text_input("ID", value=initial.get("id", "")),
            "title": st.text_input("Title", value=initial.get("title", "")),
            "text": st.text_area("Passage text", value=initial.get("text", ""), height=180),
            "source_url": st.text_input("Source URL", value=initial.get("source_url", "")),
            "last_updated": st.text_input("Last updated (YYYY-MM-DD)", value=initial.get("last_updated", "")),
            "language": st.text_input("Language", value=initial.get("language", "en")),
        }
        submitted = st.form_submit_button("Save passage")
    if submitted:
        updated = [dict(row) for row in rows]
        if selected == "New passage":
            updated.append(values)
        else:
            updated = [values if row["id"] == selected else row for row in updated]
        try:
            save_kb(updated, path)
        except (OSError, ValueError) as error:
            st.error(str(error))
            return
        st.cache_resource.clear()
        st.success("Knowledge base saved. Search index will reload now.")
        st.rerun()


if st.query_params.get("admin") == "1":
    admin_page()
    st.stop()

if st.session_state.active_chat_id is None:
    new_chat()

with st.sidebar:
    ui.sidebar_brand()
    st.button("New conversation", key="new_conversation", icon=":material/add:",
        on_click=new_chat, type="primary", width="stretch")
    language = st.selectbox("Reply language preference", ("English", "Roman Urdu", "اردو"), key="reply_language")
    st.caption("Answers quote the knowledge base in its original language.")
    st.markdown("#### Topics")
    for number, (label, query) in enumerate(ui.TOPIC_QUESTIONS):
        st.button(label, key=f"topic_{number}", on_click=ui.queue_question,
            args=(query,), type="tertiary", width="stretch")
    st.markdown("#### Recent conversations")
    for chat_item in st.session_state.chats:
        title = mask_personal_data(chat_item["title"])
        label = title if len(title) < 32 else title[:29] + "..."
        st.button(label, key=f"chat_{chat_item['id']}", on_click=open_chat,
            args=(chat_item["id"],), width="stretch",
                  type="primary" if chat_item["id"] == st.session_state.active_chat_id else "tertiary")

st.title("License Sahulat")
st.caption("Your Road. Your Right.")
chat = next(item for item in st.session_state.chats if item["id"] == st.session_state.active_chat_id)
if not chat["messages"]:
    ui.welcome()
else:
    for turn_number, (question, reply) in enumerate(chat["messages"]):
        ui.render_turn(question, reply, turn_number)

placeholder = {
    "English": "Ask about your driving licence...",
    "Roman Urdu": "Driving licence ke bare mein poochain...",
    "اردو": "ڈرائیونگ لائسنس کے بارے میں پوچھیں...",
}[language]
raw = st.chat_input(placeholder, key="composer", max_chars=500)
if st.session_state.get("pending_question") is not None:
    raw = st.session_state.pop("pending_question")

if raw is not None:
    question = clean(raw[:500])
    now = time.monotonic()
    allowed, recent = rate_limit_allows(st.session_state.request_times, now)
    limiter = shared_limiter()
    allowed = allowed and limiter.try_acquire("all-chat", now, 120, 60)
    if not allowed:
        st.error("Rate limit reached. Please wait before asking again.")
        st.stop()
    st.session_state.request_times = recent + [now]
    if is_personal_status_question(question):
        reply = Reply(REFUSAL)
    else:
        reply = index.answer(raw)
    safe_question = mask_personal_data(question) or "(empty input)"
    chat["messages"].append((safe_question, reply))
    if chat["title"] == "New chat":
        chat["title"] = safe_question[:80]
    st.rerun()
