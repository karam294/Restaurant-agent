# Booking agent: the AI reads the customer's message, Python checks and saves.
# It remembers the booking between messages in "state" until it is done.
import re
from datetime import date, datetime

from agent_platform import booking_db as db
from agent_platform import llm
from agent_platform.llm import ask_json

# The form the AI must fill in from each message
SHAPE = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["book", "cancel", "check", "yes", "no", "other"]},
        "date": {"type": "string", "description": "YYYY-MM-DD, or empty if not given"},
        "time": {"type": "string", "description": "HH:MM in 24-hour time, or empty if not given"},
        "people": {"type": "integer", "description": "number of people, or 0 if not given"},
        "name": {"type": "string", "description": "the customer's name, or empty if not given"},
        "phone": {"type": "string", "description": "phone number, or empty if not given"},
        "booking_number": {"type": "integer", "description": "the booking number, or 0 if not given"},
    },
    "required": ["action", "date", "time", "people", "name", "phone", "booking_number"],
}

INSTRUCTIONS = """You read messages sent to a restaurant about table bookings.
Today is {today}. Turn words like "tomorrow" or "Friday" into a real date.
Booking details collected so far: {draft}
Customer message: "{message}"
Fill in only what the customer says in this message.
action is one of:
- "book": wants to book, or gives or changes booking details
- "cancel": wants to cancel a booking
- "check": only asks whether a table is free
- "yes" or "no": answers a yes/no question
- "other": the message is not about bookings"""

LABELS = {"date": "the date", "time": "the time", "people": "the number of people",
          "name": "a name for the booking", "phone": "a phone number",
          "number": "your booking number"}


def valid_date(text):
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def valid_phone(text):
    """7 to 15 digits, spaces, dots, dashes and a leading + allowed; anything else is ignored."""
    digits = re.sub(r"[\s.\-]", "", text)
    return digits if re.fullmatch(r"\+?\d{7,15}", digits) else ""


def valid_name(text):
    text = " ".join(text.split())
    return text if 1 < len(text) <= 40 and not re.search(r"\d", text) else ""


def valid_time(text):
    return text if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", text) else ""


def nice_date(iso):
    return datetime.fromisoformat(iso).strftime("%A %d %B")          # like "Sunday 29 November"


def people_text(n):
    return f"{n} person" if n == 1 else f"{n} people"


def join(fields):
    words = [LABELS[f] for f in fields]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


class BookingAgent:
    def __init__(self):
        db.init_db()

    def handle(self, message, state=None):
        if state is None:
            state = {}
        draft = state.setdefault("booking", {})
        prompt = INSTRUCTIONS.format(today=date.today().strftime("%A %Y-%m-%d"),
                                     draft=draft or "nothing yet", message=message)
        try:
            found = ask_json(prompt, SHAPE)                 # the AI fills in the form
        except Exception as error:                          # no internet, free limit reached...
            # The main and backup models both failed: pass the message on, so the orchestrator
            # tries the next agent and then hands over to a person (slide 9). The draft is kept.
            return {"status": "error", "answer": "", "data": {"AI error": str(error)}}
        data = {"AI understood": found, "AI model": llm.last_model}   # shows when the backup was used
        action = found["action"]
        if action == "other":
            return {"status": "not_mine", "answer": "", "data": data}

        # 1. Keep the details the customer gave, after checking their format
        self.update_draft(draft, found)

        # 2. Work out the goal: book, cancel or just check
        if action == "cancel":
            draft["goal"] = "cancel"
        elif action == "check" and "goal" not in draft:
            draft["goal"] = "check"
        elif action == "book" and draft.get("goal") != "cancel":
            draft["goal"] = "book"
        goal = draft.get("goal", "book")
        data["booking so far"] = dict(draft)

        if goal == "cancel":
            return self.cancel(state, draft, data, action)
        if action == "yes" and draft.get("waiting_for_yes"):
            return self.save(state, draft, data)
        if action == "no":
            if draft.pop("waiting_for_yes", None):
                return self.reply(state, "No problem. What would you like to change?", data)
            return self.finish(state, "OK, I've stopped the booking. Anything else?", data)
        return self.prepare(state, draft, goal, data)

    def update_draft(self, draft, found):
        cleaned = {"date": valid_date(found["date"]), "time": valid_time(found["time"]),
                   "people": found["people"] if found["people"] > 0 else None,
                   "name": valid_name(found["name"]), "phone": valid_phone(found["phone"]),
                   "number": found.get("booking_number") if (found.get("booking_number") or 0) > 0 else None}
        for field, value in cleaned.items():
            if value and draft.get(field) != value:
                draft[field] = value
                draft.pop("waiting_for_yes", None)          # a detail changed: confirm again

    def prepare(self, state, draft, goal, data):
        needed = ["date", "time", "people"] + (["name", "phone"] if goal == "book" else [])
        missing = [f for f in needed if not draft.get(f)]
        if missing:
            return self.reply(state, f"Sure. To continue, I still need {join(missing)}.", data)

        problem = db.check_request(draft["date"], draft["time"], draft["people"])
        if problem:
            if draft["people"] > db.MAX_PEOPLE:
                return self.finish(state, problem, data)
            draft.pop("time")
            return self.reply(state, problem + " Which other date or time would suit you?", data)

        table = db.find_free_table(draft["date"], draft["time"], draft["people"])
        data["free table"] = table
        when = f"{nice_date(draft['date'])} at {draft['time']} for {people_text(draft['people'])}"
        if table is None:
            draft.pop("time")
            return self.reply(state, f"Sorry, we have no free table on {when}. "
                                     "Would another time suit you?", data)
        if goal == "check":
            draft["goal"] = "book"
            return self.reply(state, f"Yes, we have a table on {when}. Shall I book it? "
                                     "I'll need a name and a phone number.", data)
        draft["waiting_for_yes"] = True
        return self.reply(state, f"Please confirm: a table on {when}, under the name "
                                 f"{draft['name']} ({draft['phone']}). Shall I book it?", data)

    def save(self, state, draft, data):
        number = db.book(draft["name"], draft["phone"], draft["date"], draft["time"], draft["people"])
        if number is None:                                  # someone took the table meanwhile
            draft.pop("waiting_for_yes", None)
            draft.pop("time")
            return self.reply(state, "Sorry, that table was just taken. Which other time would suit you?", data)
        data["booking number"] = number
        answer = (f"Done! Your booking number is {number}. "
                  f"We hold your table for 15 minutes after {draft['time']}.")
        return self.finish(state, answer, data)

    def cancel(self, state, draft, data, action):
        """Cancel ONE booking: it needs the booking number and the phone it was made with,
        and the customer must say yes after seeing it. The AI never cancels on its own."""
        missing = [f for f in ("number", "phone") if not draft.get(f)]
        if missing:
            return self.reply(state, f"To find your booking, I need {join(missing)}.", data)
        booking = db.find_booking(draft["number"], draft["phone"])
        if booking is None:
            return self.finish(state, f"I couldn't find booking {draft['number']} with that phone number. "
                                      "Would you like to talk to our staff?", data)
        if action == "no":
            return self.finish(state, "OK, your booking stays as it is.", data)
        if action == "yes" and draft.get("waiting_for_yes"):
            db.cancel_booking(draft["number"], draft["phone"])
            data["cancelled"] = draft["number"]
            return self.finish(state, f"Booking {draft['number']} is cancelled.", data)
        draft["waiting_for_yes"] = True
        when = f"{nice_date(booking['date'])} at {booking['time']} for {people_text(booking['people'])}"
        return self.reply(state, f"I found booking {draft['number']}: a table on {when}, under the name "
                                 f"{booking['name']}. Shall I cancel it?", data)

    def reply(self, state, answer, data):
        state["active_agent"] = "booking"                  # the conversation continues with me
        return {"status": "ok", "answer": answer, "data": data}

    def finish(self, state, answer, data):
        state.pop("booking", None)                          # forget the draft: this task is over
        state.pop("active_agent", None)
        return {"status": "ok", "answer": answer, "data": data}


# This part only runs when you start this file directly: chat with the agent in the terminal.
if __name__ == "__main__":
    agent = BookingAgent()
    state = {}
    print("Type booking messages. Press Enter on an empty line to stop.")
    while True:
        message = input("You: ")
        if not message:
            break
        print("Bot:", agent.handle(message, state)["answer"])
