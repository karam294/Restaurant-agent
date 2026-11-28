# Handoff to a person: saves the customer's case for staff, with a short summary
# written by the AI, and brings the staff answer back to the customer.
import json
from datetime import datetime

from agent_platform.booking_db import DATA_DIR, connect
from agent_platform.llm import ask

HANDOFF_DB = DATA_DIR / "handoffs.db"   # shared by the customer page and the staff page


def init():
    with connect(HANDOFF_DB) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS handoffs (
                           id           INTEGER PRIMARY KEY AUTOINCREMENT,
                           session      TEXT NOT NULL,     -- which customer chat
                           question     TEXT NOT NULL,     -- what we could not answer
                           summary      TEXT NOT NULL,     -- written by the AI for staff
                           conversation TEXT NOT NULL,     -- the last messages
                           status       TEXT NOT NULL DEFAULT 'waiting',  -- waiting, answered, delivered
                           answer       TEXT,
                           created      TEXT NOT NULL,
                           topic        TEXT NOT NULL DEFAULT 'general')""")
        # A database made before topics existed gets the new column added, keeping its cases
        columns = [row[1] for row in con.execute("PRAGMA table_info(handoffs)")]
        if "topic" not in columns:
            con.execute("ALTER TABLE handoffs ADD COLUMN topic TEXT NOT NULL DEFAULT 'general'")


def summarize(question, history):
    chat = "\n".join(f"{m['role']}: {m['content']}" for m in history[-10:])
    prompt = (f"Summarize this restaurant chat for a staff member in at most 3 short lines: "
              f"what the customer needs, what the assistant already tried, and any details "
              f"given (name, phone, date). The open question is: \"{question}\"\n\nChat:\n{chat}")
    try:
        return ask(prompt)
    except Exception:                     # no AI right now: staff still get the question
        return f"Customer asked: {question}"


def create(session, question, history, topic="general"):
    summary = summarize(question, history)
    with connect(HANDOFF_DB) as con:
        cursor = con.execute("""INSERT INTO handoffs (session, question, summary, conversation, created, topic)
                                VALUES (?, ?, ?, ?, ?, ?)""",
                             (session, question, summary, json.dumps(history[-10:]),
                              datetime.now().strftime("%Y-%m-%d %H:%M"), topic))
        return cursor.lastrowid, summary


def waiting():
    with connect(HANDOFF_DB) as con:
        rows = con.execute("SELECT * FROM handoffs WHERE status = 'waiting' ORDER BY id").fetchall()
        return [dict(row) for row in rows]


def answer(handoff_id, text):
    with connect(HANDOFF_DB) as con:
        con.execute("UPDATE handoffs SET status = 'answered', answer = ? WHERE id = ?", (text, handoff_id))


def new_answers(session):
    """Staff answers for this customer that have not been shown yet."""
    with connect(HANDOFF_DB) as con:
        rows = con.execute("""SELECT id, answer FROM handoffs
                              WHERE session = ? AND status = 'answered' ORDER BY id""",
                           (session,)).fetchall()
        con.executemany("UPDATE handoffs SET status = 'delivered' WHERE id = ?",
                        [(row["id"],) for row in rows])
        return [row["answer"] for row in rows]
