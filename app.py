from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

from agent_platform.orchestrator import Orchestrator

ROOT = Path(__file__).parent
config = yaml.safe_load((ROOT / "clients" / "olive_thyme" / "config.yaml").read_text(encoding="utf-8"))

st.set_page_config(page_title=config["name"] + " assistant", layout="wide")
st.title(config["name"] + " assistant")


@st.cache_resource          # build the orchestrator once, not again on every click
def get_orchestrator():
    return Orchestrator()


orchestrator = get_orchestrator()

if "messages" not in st.session_state:
    st.session_state.messages = []
    st.session_state.last_trace = None
    st.session_state.agent_state = {}       # what the agents remember about this conversation

chat_col, inside_col = st.columns([2, 1])

with chat_col:
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.write(m["content"])

with inside_col:
    st.subheader("Inside view")
    trace = st.session_state.last_trace
    if trace is None:
        st.caption("Send a message to see how it is handled.")
    else:
        r = trace["router"]
        st.write(f"**Handled by:** {trace['handled_by']}  |  **Why:** {trace['reason']}")
        st.write(f"**Router:** {r['action']} {r['intent']}  |  **Confidence:** {r['score']}  |  **Gap:** {r['gap']}")
        st.bar_chart(pd.DataFrame({"score": r["all"]}))
        if "agent" in trace:
            st.write("**What the agent found:**")
            st.json(trace["agent"]["data"])

prompt = st.chat_input("Ask about the menu, bookings or opening hours")
if prompt:
    answer, trace = orchestrator.handle(prompt, st.session_state.agent_state)
    st.session_state.messages.append({"role": "user", "content": prompt})
    st.session_state.messages.append({"role": "assistant", "content": answer})
    st.session_state.last_trace = trace
    st.rerun()