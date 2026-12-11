"""Streamlit presentation components for the License Sahulat chat."""

from pathlib import Path

import streamlit as st
from search import official

ROOT = Path(__file__).parent
LOGO = ROOT / "assets" / "logo.svg"
JOURNEY = ROOT / "assets" / "journey.svg"
STYLES = ROOT / "styles.css"

QUICK_QUESTIONS = (
    ("Get my first licence", "How do I get a driving licence in Punjab?"),
    ("Learner permit documents", "What documents do I need for a learner permit?"),
    ("Check licence fees", "What is the fee for a motorcycle licence?"),
    ("Renew a licence", "How do I renew my licence?"),
)

TOPIC_QUESTIONS = (
    ("First licence", "How do I get a driving licence in Punjab?"),
    ("Learner permit", "What documents do I need for a learner permit?"),
    ("Fees", "What is the fee for a motorcycle licence?"),
    ("Renewal", "How do I renew my licence?"),
    ("Driving test", "When can I take my driving test?"),
    ("E-licence", "Is the e-licence on my phone valid?"),
)


def apply_styles():
    stylesheet = STYLES.read_text(encoding="utf-8")
    st.html(f"<style>{stylesheet}</style>")


def sidebar_brand():
    st.image(str(LOGO), width=46)
    st.markdown("### License Sahulat")
    st.caption("Your Road. Your Right.")


def welcome():
    left, right = st.columns([1.55, 1], vertical_alignment="center")
    with left:
        st.caption("PUNJAB DRIVING LICENCE GUIDE")
        st.markdown("# Your next journey")
        st.markdown("Ask a licence question in English, Urdu or Roman Urdu. Get an answer from the knowledge base with its source.")
    with right:
        st.image(str(JOURNEY), width="stretch")
    st.markdown("## Start with a question")
    with st.container(key="quick_questions"):
        columns = st.columns(2, gap="small")
        for index, (label, question) in enumerate(QUICK_QUESTIONS):
            with columns[index % 2]:
                st.button(label, key=f"quick_{index}", on_click=queue_question, args=(question,), width="stretch")


def queue_question(question):
    st.session_state.pending_question = question


def render_source(row, key, label="View source"):
    with st.container(key=key):
        with st.expander(label, icon=":material/source:"):
            if row.get("title"):
                st.text(row["title"])
            st.text(f"Passage ID: {row['id']}")
            if row.get("last_updated"):
                st.text(f"Last updated: {row['last_updated']}")
            if row.get("language"):
                st.text(f"Language: {row['language']}")
            st.text(row["text"])
            if official(row["source_url"]):
                st.link_button("Open cited URL", row["source_url"], icon=":material/open_in_new:")
            else:
                st.text(row["source_url"])


def render_turn(question, reply, index):
    with st.chat_message("user"):
        st.text(question)
    with st.chat_message("assistant", avatar=str(LOGO)):
        st.text(reply.message)
        if reply.warning:
            st.warning(reply.warning)
        if reply.conflicts:
            for offset, row in enumerate(reply.conflicts):
                render_source(row, f"conflict_{index}_{offset}", "Conflicting claim")
        elif reply.row:
            render_source(reply.row, f"answer_{index}", "Supported passage")
        if reply.candidates:
            with st.expander("Other relevant passages"):
                already_shown = {row["id"] for row in reply.conflicts or []}
                if reply.row:
                    already_shown.add(reply.row["id"])
                other_candidates = [item for item in reply.candidates if item["row"]["id"] not in already_shown]
                for offset, item in enumerate(other_candidates):
                    row = item["row"]
                    st.caption(f"{row['id']} · similarity {item['score']:.3f}")
                    render_source(row, f"candidate_{index}_{offset}")


def render_history(history):
    for index, (question, reply) in enumerate(history):
        render_turn(question, reply, index)
