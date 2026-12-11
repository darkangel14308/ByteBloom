import csv
import time

import streamlit as st

from search import (Search, admin_authenticated, clean, kb_path, official,
                    SharedRateLimiter, admin_login_allowed, mask_personal_data,
                    rate_limit_allows, save_kb)

st.set_page_config(page_title="License Sahulat", page_icon="🪪", layout="centered")
st.title("License Sahulat")
st.write("Ask about a Punjab driving licence in English, Urdu or Roman Urdu.")


@st.cache_resource(max_entries=2)
def load(data):
    return Search(data)


@st.cache_resource
def shared_limiter():
    return SharedRateLimiter()


path = kb_path()
try:
    data = path.read_bytes()
    index = load(data)
except (OSError, ValueError, csv.Error) as error:
    st.error(f"Check {path} or set LICENSE_KB_PATH to a valid organizer CSV. {error}")
    st.stop()

if st.session_state.get("kb") != data:
    st.session_state.kb = data
    st.session_state.history = []
    st.session_state.request_times = []
    st.session_state.admin_failures = []


def render_source(row, label):
    st.text(f"{label} · {row['id']} · {row['last_updated']}")
    st.text(row["text"])
    if official(row["source_url"]):
        st.link_button(row["source_url"], row["source_url"], key=f"{label}-{row['id']}")
    else:
        st.text(row["source_url"])


def render(question, reply):
    with st.chat_message("user"):
        st.text(mask_personal_data(question))
    with st.chat_message("assistant"):
        st.text(reply.message)
        if reply.warning:
            st.warning(reply.warning)
        if reply.conflicts:
            for source in reply.conflicts:
                render_source(source, "Conflicting claim")
        elif reply.row:
            render_source(reply.row, "Supported passage")
        if reply.candidates:
            with st.expander("Top 3 retrieved sources"):
                for candidate in reply.candidates:
                    row = candidate["row"]
                    label = "Supports answer" if reply.row and row["id"] == reply.row["id"] else "Related passage"
                    st.write(f"{label} · similarity {candidate['score']:.3f}")
                    render_source(row, label)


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
    login_allowed, recent_failures = admin_login_allowed(st.session_state.admin_failures, now)
    login_allowed = login_allowed and limiter.allowed("admin-failures", now, limit=5, window=60)
    if not login_allowed:
        st.error("Too many failed attempts. Wait one minute before trying again.")
        return
    entered = st.text_input("Admin password", type="password")
    if not admin_authenticated(entered, password):
        if entered:
            st.session_state.admin_failures = recent_failures + [now]
            limiter.record("admin-failures", now, window=60)
            st.error("Password is incorrect.")
        return
    st.session_state.admin_failures = []

    rows = index.rows
    existing_ids = [row["id"] for row in rows]
    selected = st.selectbox("Passage to edit, or add a new passage", ["New passage"] + existing_ids)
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

for question, reply in st.session_state.history:
    render(question, reply)

raw = st.chat_input("Ask a licence question")
if raw is not None:
    now = time.monotonic()
    allowed, recent = rate_limit_allows(st.session_state.request_times, now)
    limiter = shared_limiter()
    allowed = allowed and limiter.try_acquire("all-chat", now, limit=120, window=60)
    if not allowed:
        st.error("Rate limit reached. Please wait a minute before asking again.")
    else:
        st.session_state.request_times = recent + [now]
        reply = index.answer(raw)
        question = mask_personal_data(clean(raw[:500])) or "(empty input)"
        st.session_state.history.append((question, reply))
        render(question, reply)
