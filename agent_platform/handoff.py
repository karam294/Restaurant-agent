# Handoff to a person: saves the customer's case for staff, with a short summary
# written by the AI, and brings the staff answer back to the customer.
import json
import re
from datetime import datetime

from agent_platform.booking_db import DATA_DIR, connect
from agent_platform.llm import ask

HANDOFF_DB = DATA_DIR / "handoffs.db"   # shared by the customer page and the staff page

# Language of the case, so the right person picks it up (slide 9: "by topic and language")
ARABIZI_WORDS = {"kifak", "kifik", "kif", "shu", "shou", "baddi", "badde", "bade", "fi", "ma3", "inno",
                 "ktir", "kteer", "yalla", "habibi", "marhaba", "mersi", "ana", "enta", "inta", "lesh",
                 "hayda", "hek", "bas", "wen", "ween", "shukran", "yislamo", "3am", "mnih", "ahla", "kamen"}
FRENCH_WORDS = {"bonjour", "bonsoir", "merci", "je", "vous", "pour", "une", "avez", "ouvert", "livraison",
                "plait", "oui", "combien", "avec", "sans", "allergique", "voudrais", "est", "les", "des"}
FRENCH_ACCENTS = "àâçèéêîôùû"   # letters that mostly appear in French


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
        if "language" not in columns:
            con.execute("ALTER TABLE handoffs ADD COLUMN language TEXT NOT NULL DEFAULT 'English'")


def detect_language(text):
    """Arabic letters, Arabizi (Arabic in Latin letters and digits), French, or English."""
    if re.search(r"[\u0600-\u06FF]", text):
        return "Arabic"
    text = text.lower()
    words = re.findall(r"[a-z0-9\u00e0-\u00ff']+", text)
    arabizi = 0
    for word in words:
        if re.fullmatch(r"\d+(am|pm|st|nd|rd|th|h|min|ppl|pax)", word):
            continue                              # "7pm", "2nd": English, not Arabizi
        if re.fullmatch(r"[a-z]*[2357][a-z]+|[a-z]+[2357][a-z]*", word):
            arabizi += 2                          # "ma3", "7ajez": digits used as Arabic letters
        elif word in ARABIZI_WORDS:
            arabizi += 1
    if arabizi >= 2:
        return "Arabizi"
    french = sum(word in FRENCH_WORDS for word in words) + 2 * any(c in FRENCH_ACCENTS for c in text)
    return "French" if french >= 2 else "English"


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
    said = " ".join([question] + [m["content"] for m in history[-6:] if m["role"] == "user"])
    with connect(HANDOFF_DB) as con:
        cursor = con.execute("""INSERT INTO handoffs (session, question, summary, conversation, created,
                                                      topic, language)
                                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                             (session, question, summary, json.dumps(history[-10:]),
                              datetime.now().strftime("%Y-%m-%d %H:%M"), topic, detect_language(said)))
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
