import csv
import streamlit as st
from search import Search, clean, kb_path, official, mask_personal_data

st.set_page_config(page_title="License Sahulat")
st.title("License Sahulat")
st.write("Ask about a Punjab driving licence in English, Urdu or Roman Urdu.")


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
        st.text(mask_personal_data(question))
    with st.chat_message("assistant"):
        st.text(reply.message)
        if reply.row:
            row = reply.row
            st.markdown("**Supported answer from Source " + row["id"] + "**")
        if reply.candidates:
            with st.expander("Top 3 relevant sources and scores"):
                for candidate in reply.candidates:
                    source = candidate["row"]
                    label = "Supports answer" if reply.row and source["id"] == reply.row["id"] else "Related passage"
                    st.write(f"{label} · {source['id']} · similarity {candidate['score']:.3f}")
                    st.text(source["text"])
                    if official(source["source_url"]):
                        st.link_button(source["source_url"], source["source_url"], key=f"{source['id']}-{candidate['score']}")
                    else:
                        st.text(source["source_url"])


for question, reply in st.session_state.history:
    render(question, reply)
raw = st.chat_input("Ask a licence question")
if raw is not None:
    reply = index.answer(raw)
    question = mask_personal_data(clean(raw[:500])) or "(empty input)"
    st.session_state.history.append((question, reply))
    render(question, reply)
