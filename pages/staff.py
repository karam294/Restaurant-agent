# Staff page: knowledge warnings, the Stop switch, monitoring,
# and customers waiting for a person, sorted by topic. Only staff with the password get in.
import hmac
import json
import os

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from agent_platform import client, control, handoff, kg, learning, monitor, versions

st.set_page_config(page_title="Staff panel", layout="wide")
st.title(f"Staff panel: {client.config()['name']}")

# ---------- Staff login: customers' details and the controls are for staff only ----------
load_dotenv()
STAFF_PASSWORD = os.getenv("STAFF_PASSWORD", "staff")     # set STAFF_PASSWORD in .env to change it
if not st.session_state.get("staff_logged_in"):
    typed = st.text_input("Staff password", type="password")
    if typed and hmac.compare_digest(typed, STAFF_PASSWORD):
        st.session_state["staff_logged_in"] = True
        st.rerun()
    if typed:
        st.error("Wrong password.")
    st.stop()                                              # nothing below is shown without it
with st.sidebar:
    if st.button("Log out of the staff page"):
        st.session_state.pop("staff_logged_in", None)
        st.rerun()

handoff.init()

# ---------- Alerts on today's chats (slide 6: found before customers complain) ----------
for level, text in monitor.alerts(waiting=len(handoff.waiting())):
    (st.error if level == "error" else st.warning)(text)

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

# ---------- Versions of the knowledge, with rollback (slides 2 and 7) ----------
saved = versions.all_versions()
with st.expander(f"Versions: live is {versions.live() or 'not saved yet'}, {len(saved)} saved"):
    st.caption("A version holds the menu, the policies, the router examples and the learned answers.")
    if "versions_message" in st.session_state:
        st.success(st.session_state.pop("versions_message"))
    col_note, col_save = st.columns([4, 1])
    note = col_note.text_input("Note for this version", placeholder="e.g. new summer prices")
    if col_save.button("Save current version"):
        st.session_state["versions_message"] = f"Saved {versions.save(note)['name']}."
        st.rerun()
    for version in saved[:10]:
        col_text, col_button = st.columns([4, 1])
        live_mark = "  (live)" if version["name"] == versions.live() else ""
        col_text.write(f"**{version['name']}**{live_mark} · {version['saved']} · {version['note']}")
        if col_button.button("Roll back", key=f"rollback-{version['name']}"):
            backup = versions.rollback(version["name"])
            st.session_state["versions_message"] = (f"Rolled back to {version['name']}. "
                                                    f"The files from before are kept as {backup['name']}.")
            st.rerun()

st.divider()

# ---------- The queue, by topic (slide 9) ----------
cases = handoff.waiting()
topics = sorted({case["topic"] for case in cases})
languages = sorted({case["language"] for case in cases})
col_title, col_topic, col_language, col_refresh = st.columns([3, 2, 2, 1])
col_title.subheader(f"Waiting customers: {len(cases)}")
chosen = col_topic.selectbox("Topic", ["all"] + topics)
chosen_language = col_language.selectbox("Language", ["all"] + languages)
if col_refresh.button("Refresh"):
    st.rerun()

if not cases:
    st.info("No customers waiting.")

for case in cases:
    if chosen != "all" and case["topic"] != chosen:
        continue
    if chosen_language != "all" and case["language"] != chosen_language:
        continue
    with st.container(border=True):
        st.subheader(f"Case {case['id']}  |  topic: {case['topic']}  |  {case['language']}  |  {case['created']}")
        st.write(f"**Customer's question:** {case['question']}")
        st.write("**Summary:**")
        st.write(case["summary"])
        with st.expander("Full conversation"):
            for m in json.loads(case["conversation"]):
                st.write(f"**{m['role']}:** {m['content']}")
        reply = st.text_area("Your answer", key=f"answer-{case['id']}")
        remember = st.checkbox("Remember this answer for similar questions", value=False,
                               key=f"remember-{case['id']}")
        if st.button("Send to customer", key=f"send-{case['id']}") and reply.strip():
            handoff.answer(case["id"], reply.strip())
            if remember:                     # staff decide what the system learns
                learning.save(case["question"], reply.strip())
            st.rerun()
