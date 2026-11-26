import streamlit as st
import yaml
from pathlib import Path

ROOT = Path(__file__).parent
CLIENT_DIR = ROOT / "clients" / "olive_thyme"
config = yaml.safe_load((CLIENT_DIR / "config.yaml").read_text(encoding="utf-8"))

st.set_page_config(page_title=config["name"] + " assistant", layout="wide")
st.title(config["name"] + " assistant")

if "messages" not in st.session_state:
    st.session_state.messages = []

chat_col, inside_col = st.columns([2, 1])

with chat_col:
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.write(m["content"])

with inside_col:
    st.subheader("Inside view")
    st.caption("Agent, confidence and checks will show here.")
    st.write("Agents on:", ", ".join(config["agents"]))

prompt = st.chat_input("Ask about the menu, bookings or opening hours")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    # Placeholder until the orchestrator exists: echo the message back.
    st.session_state.messages.append({"role": "assistant", "content": "(echo) " + prompt})
    st.rerun()
