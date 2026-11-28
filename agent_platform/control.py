# The Stop switch (slide 7): staff can switch the agent off for this client.
# While it is off, every customer chat goes straight to a person.
import json
from datetime import datetime

from agent_platform import client

STATUS_FILE = client.DATA_DIR / "status.json"


def status():
    if not STATUS_FILE.exists():
        return {"stopped": False}
    return json.loads(STATUS_FILE.read_text(encoding="utf-8"))


def is_stopped():
    return status().get("stopped", False)


def set_stopped(stopped):
    client.DATA_DIR.mkdir(parents=True, exist_ok=True)
    record = {"stopped": stopped, "changed": datetime.now().strftime("%Y-%m-%d %H:%M")}
    STATUS_FILE.write_text(json.dumps(record), encoding="utf-8")
