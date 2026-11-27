# Staff page: customers waiting for a person, with the AI's summary of each chat.
import json

import streamlit as st

from agent_platform import handoff, learning

st.set_page_config(page_title="Staff panel", layout="wide")
st.title("Staff panel")
handoff.init()

if st.button("Refresh"):
    st.rerun()

cases = handoff.waiting()
if not cases:
    st.info("No customers waiting.")

for case in cases:
    with st.container(border=True):
        st.subheader(f"Case {case['id']}  |  {case['created']}")
        st.write(f"**Customer's question:** {case['question']}")
        st.write("**Summary:**")
        st.write(case["summary"])
        with st.expander("Full conversation"):
            for m in json.loads(case["conversation"]):
                st.write(f"**{m['role']}:** {m['content']}")
        reply = st.text_area("Your answer", key=f"answer-{case['id']}")
        remember = st.checkbox("Remember this answer for similar questions", value=True,
                               key=f"remember-{case['id']}")
        if st.button("Send to customer", key=f"send-{case['id']}") and reply.strip():
            handoff.answer(case["id"], reply.strip())
            if remember:                     # staff decide what the system learns
                learning.save(case["question"], reply.strip())
            st.rerun()