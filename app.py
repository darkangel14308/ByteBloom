import csv
import streamlit as st
from search import Search, clean, kb_path, official

st.set_page_config(page_title="License Sahulat")
st.title("License Sahulat")
st.write("Ask about a Punjab driving licence in English or Roman Urdu.")


@st.cache_resource(max_entries=2)
def load(data):
    return Search(data)


path = kb_path()
try:
    data = path.read_bytes()
    index = load(data)
except (OSError, ValueError, csv.Error) as error:
    st.error(f"Check {path} or set LICENSE_KB_PATH to a valid organizer CSV. {error}")
    st.stop()

# Discard stale replies when the underlying knowledge base changes.
if st.session_state.get("kb") != data:
    st.session_state.kb = data
    st.session_state.history = []


def render(question, reply):
    with st.chat_message("user"):
        st.text(question)
    with st.chat_message("assistant"):
        st.text(reply.message)
        if reply.row:
            row = reply.row
            st.text("Source " + row["id"])
            if official(row["source_url"]):
                st.link_button(row["source_url"], row["source_url"])
            else:
                st.text(row["source_url"])


for question, reply in st.session_state.history:
    render(question, reply)
raw = st.chat_input("Ask a licence question")
if raw is not None:
    reply = index.answer(raw)
    question = clean(raw[:500]) or "(empty input)"
    st.session_state.history.append((question, reply))
    render(question, reply)
