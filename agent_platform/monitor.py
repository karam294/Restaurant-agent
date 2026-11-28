# Monitoring: turns the log (one line per message, data/<client>/trace.jsonl) into
# a few numbers the owner can read. Shown on the staff page, or in the terminal:
#   python -m agent_platform.monitor
import json
from collections import Counter
from datetime import date

from agent_platform.logger import TRACE_FILE

AGENTS = {"menu", "info", "booking", "staff memory", "small talk"}   # answered without a person
DONT_KNOW = {"router found no match", "no agent could answer"}
# Alerts (slide 6: "problems found only by complaints -> live alerts"), checked on today's chats
MIN_MESSAGES = 10          # percentages only mean something after this many messages
DONT_KNOW_ALERT = 25       # % of messages answered "I don't know"
STAFF_ALERT = 30           # % of messages sent to staff
BLOCKED_ALERT = 3          # prompt-injection attempts blocked
WAITING_ALERT = 3          # customers waiting for staff
SLOW_ALERT_MS = 5000       # the slowest 5% of replies take longer than this
# Who handled the message, in words the owner understands
LABELS = {"menu": "Menu agent", "info": "Info agent", "booking": "Booking agent",
          "staff memory": "Staff memory", "staff": "Staff", "input guard": "Blocked",
          "small talk": "Greeting / thanks",
          "orchestrator": "Question back / I don't know"}


def load(include_tests=False, today_only=False):
    """Every logged message, oldest first. Test runs (session 'test-...') are left out by default."""
    if not TRACE_FILE.exists():
        return []
    rows = []
    for line in TRACE_FILE.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:            # an empty or damaged line: skip it
            continue
        if not include_tests and str(row["session"]).startswith("test-"):
            continue
        if today_only and not row["time"].startswith(date.today().isoformat()):
            continue
        rows.append(row)
    return rows


def could_not_answer(row):
    """A question the agents had no answer for: this is what to teach them next."""
    if row["handled_by"] == "orchestrator":
        return row["reason"] in DONT_KNOW
    return row["handled_by"] == "staff" and "without an answer" in str(row["reason"])


def summary(rows):
    total = len(rows)

    def count(test):
        return sum(1 for row in rows if test(row))

    def percent(number):
        return round(100 * number / total) if total else 0

    answered = count(lambda r: r["handled_by"] in AGENTS)
    to_staff = count(lambda r: r["handled_by"] == "staff")
    times = sorted(r["latency_ms"] for r in rows)
    return {
        "messages": total,
        "conversations": len({r["session"] for r in rows}),
        "answered by agents": answered, "answered %": percent(answered),
        "sent to staff": to_staff, "staff %": percent(to_staff),
        "dont know": count(lambda r: r["handled_by"] == "orchestrator" and r["reason"] in DONT_KNOW),
        "clarifying questions": count(lambda r: str(r["reason"]).startswith("router not sure")),
        "blocked": count(lambda r: r["handled_by"] == "input guard"),
        "safety replacements": count(lambda r: any("FAILED" in check for check in r["checks"])),
        "average ms": round(sum(times) / total) if total else 0,
        "95% within ms": times[int(0.95 * (total - 1))] if total else 0,
        "by handler": Counter(LABELS.get(r["handled_by"], str(r["handled_by"])) for r in rows),
        "not answered": [r for r in rows if could_not_answer(r)],
    }


def alerts(waiting=0):
    """Problems in today's real chats, worst first: a list of (level, message)."""
    s = summary(load(today_only=True))
    found = []
    if s["safety replacements"]:
        n = s["safety replacements"]
        found.append(("error", f"The safety check replaced {n} {'reply' if n == 1 else 'replies'} today: an agent "
                               "gave an allergen answer the menu data does not support. Check the menu."))
    enough = s["messages"] >= MIN_MESSAGES
    dont_know = round(100 * s["dont know"] / s["messages"]) if s["messages"] else 0
    if enough and dont_know >= DONT_KNOW_ALERT:
        found.append(("warning", f"{dont_know}% of today's messages got \"I don't know\". "
                                 "See what the agents could not answer in Monitoring."))
    if enough and s["staff %"] >= STAFF_ALERT:
        found.append(("warning", f"{s['staff %']}% of today's messages were sent to staff."))
    if s["blocked"] >= BLOCKED_ALERT:
        found.append(("warning", f"{s['blocked']} messages were blocked as prompt-injection attempts today."))
    if waiting >= WAITING_ALERT:
        found.append(("warning", f"{waiting} customers are waiting for staff."))
    if enough and s["95% within ms"] > SLOW_ALERT_MS:
        found.append(("warning", f"Replies are slow today: the slowest 5% take more than "
                                 f"{s['95% within ms'] / 1000:.1f} seconds."))
    return found


# This part only runs when you start this file directly, to try it out.
if __name__ == "__main__":
    for title, rows in [("Real chats", load()), ("Everything, with test runs", load(include_tests=True))]:
        s = summary(rows)
        print(f"\n{title}: {s['messages']} messages in {s['conversations']} conversations")
        print(f"  answered by the agents: {s['answered by agents']} ({s['answered %']}%)")
        print(f"  sent to staff:          {s['sent to staff']} ({s['staff %']}%)")
        print(f"  I don't know: {s['dont know']} | clarifying questions: {s['clarifying questions']} | "
              f"blocked: {s['blocked']} | safety replacements: {s['safety replacements']}")
        print(f"  response time: average {s['average ms']} ms, 95% within {s['95% within ms']} ms")
        for who, number in s["by handler"].most_common():
            print(f"    {who:30} {number}")
    print("\nAlerts today:", alerts() or "none")
    print("\nLast questions the agents could not answer:")
    for row in [r for r in load() if could_not_answer(r)][-5:]:
        print(f"  {row['time']}  {row['message']}")
