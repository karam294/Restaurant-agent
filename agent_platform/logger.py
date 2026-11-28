# The log: one JSON line per message in data/trace.jsonl, with every step the system
# took (guard, router, agent, checks) and how long it took. Phone numbers in the
# customer's message and in the reply are masked.
import json
import re
from datetime import datetime

from agent_platform.booking_db import DATA_DIR

TRACE_FILE = DATA_DIR / "trace.jsonl"


def mask_phones(text):
    # 7 or more digits (spaces allowed): keep only the last 2, like ******56
    return re.sub(r"\+?\d[\d ]{5,}\d", lambda m: "******" + m.group()[-2:], text)


def log(session, message, answer, trace, latency_ms):
    router = trace["router"]
    record = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "session": session,
        "message": mask_phones(message),
        "handled_by": trace.get("handled_by"),
        "reason": trace.get("reason"),
        "router": {"action": router["action"], "intent": router["intent"],
                   "score": router["score"], "gap": router["gap"]},
        "agent_status": trace.get("agent", {}).get("status"),
        "checks": trace.get("checks", []),
        "answer": mask_phones(answer),
        "latency_ms": latency_ms,
    }
    line = json.dumps(record, ensure_ascii=False, default=str)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(TRACE_FILE, "a", encoding="utf-8") as file:
        file.write(line + "\n") 