# Staff page: knowledge warnings, the Stop switch, monitoring,
# and customers waiting for a person, sorted by topic.
import json

import pandas as pd
import streamlit as st

from agent_platform import client, control, handoff, kg, learning, monitor

st.set_page_config(page_title="Staff panel", layout="wide")
st.title(f"Staff panel: {client.config()['name']}")
handoff.init()

# ---------- Knowledge warnings (slide 5: rules flag conflicts, the owner decides) ----------
problems = kg.warnings(kg.load_graph())
if problems:
    with st.expander(f"Knowledge warnings: {len(problems)} to check", expanded=True):
        for problem in problems:
            st.warning(problem)
else:
    st.caption("Knowledge check: no contradictions or unknown ingredients in the menu.")

# ---------- The Stop switch (slide 7) ----------
if control.is_stopped():
    st.error(f"The agent is STOPPED (since {control.status()['changed']}). Every customer chat comes to staff.")
    if st.button("Start the agent again"):
        control.set_stopped(False)
        st.rerun()
else:
    st.success("The agent is running.")
    if st.button("Stop the agent: send every chat to staff"):
        control.set_stopped(True)
        st.rerun()

# ---------- Monitoring: the log turned into numbers ----------
headline = monitor.summary(monitor.load())
with st.expander(f"Monitoring: {headline['messages']} customer messages, "
                 f"{headline['answered %']}% answered by the agents"):
    col_tests, col_today = st.columns(2)
    include_tests = col_tests.checkbox("Include test runs", value=False)
    today_only = col_today.checkbox("Today only", value=False)
    s = monitor.summary(monitor.load(include_tests, today_only))
    if not s["messages"]:
        st.info("No messages logged yet for this choice.")
    else:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Messages", s["messages"])
        c2.metric("Conversations", s["conversations"])
        c3.metric("Answered by the agents", f"{s['answered %']}%", help=f"{s['answered by agents']} messages")
        c4.metric("Sent to staff", f"{s['staff %']}%", help=f"{s['sent to staff']} messages")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("\"I don't know\"", s["dont know"])
        c2.metric("Clarifying questions", s["clarifying questions"])
        c3.metric("Blocked (injection)", s["blocked"])
        c4.metric("Replaced by safety check", s["safety replacements"])
        c1, c2 = st.columns(2)
        c1.metric("Average response time", f"{s['average ms']} ms")
        c2.metric("95% of replies within", f"{s['95% within ms']} ms")
        st.write("**Who handled the messages**")
        st.bar_chart(pd.DataFrame({"messages": s["by handler"]}))
        st.write("**Last questions the agents could not answer** (what to teach them next)")
        for row in s["not answered"][-5:][::-1]:
            st.write(f"- {row['time'].replace('T', ' ')}: {row['message']}")
        if not s["not answered"]:
            st.caption("None.")

st.divider()

# ---------- The queue, by topic (slide 9) ----------
cases = handoff.waiting()
topics = sorted({case["topic"] for case in cases})
col_title, col_filter, col_refresh = st.columns([3, 2, 1])
col_title.subheader(f"Waiting customers: {len(cases)}")
chosen = col_filter.selectbox("Topic", ["all"] + topics)
if col_refresh.button("Refresh"):
    st.rerun()

if not cases:
    st.info("No customers waiting.")

for case in cases:
    if chosen != "all" and case["topic"] != chosen:
        continue
    with st.container(border=True):
        st.subheader(f"Case {case['id']}  |  topic: {case['topic']}  |  {case['created']}")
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
