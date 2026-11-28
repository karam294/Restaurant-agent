# The learning loop: answers that staff choose to remember are saved in the client's
# folder, reused for similar questions, and added to the test set.
from datetime import date
from pathlib import Path

import numpy as np
import yaml
from chromadb.utils import embedding_functions
from agent_platform import client
from agent_platform.logger import mask_phones

ROOT = Path(__file__).parent.parent
LEARNED_FILE = client.CLIENT_DIR / "learned.yaml"
CASES_FILE = client.CLIENT_DIR / "learned_tests.yaml"   # per client, so clients never mix
MIN_SIMILARITY = 0.75      # how close a new question must be to one staff already answered


def read_list(path):
    if not path.exists():
        return []
    return yaml.safe_load(path.read_text(encoding="utf-8")) or []


def write_list(path, items, header):
    text = header + yaml.safe_dump(items, allow_unicode=True, sort_keys=False)
    path.write_text(text, encoding="utf-8")


def save(question, answer):
    """Called from the staff page when staff tick 'remember this answer'.
    Phone numbers are masked first, so one customer's number is never given to another."""
    question, answer = mask_phones(question), mask_phones(answer)
    learned = read_list(LEARNED_FILE)
    learned.append({"question": question, "answer": answer, "date": date.today().isoformat()})
    write_list(LEARNED_FILE, learned, "# Answers staff chose to remember (the learning loop).\n")

    cases = read_list(CASES_FILE)         # every learned answer also becomes a test case
    numbers = [int(c["id"].split("-")[-1]) for c in cases if str(c.get("id", "")).split("-")[-1].isdigit()]
    cases.append({"id": f"learned-{max(numbers, default=0) + 1}", "message": question,
                  "expected": answer, "source": "learning loop"})
    write_list(CASES_FILE, cases, "# Test cases added by the learning loop, one per remembered answer.\n")


class Memory:
    def __init__(self):
        self.embed = embedding_functions.DefaultEmbeddingFunction()
        self.file_version = None           # when the file was last changed, the last time we read it
        self.items, self.vectors = [], None

    def refresh(self):
        """Read learned.yaml again if staff added something since last time."""
        version = LEARNED_FILE.stat().st_mtime if LEARNED_FILE.exists() else None
        if version == self.file_version:
            return
        self.file_version = version
        self.items = read_list(LEARNED_FILE)
        if self.items:
            v = np.array(self.embed([item["question"] for item in self.items]), dtype=float)
            self.vectors = v / np.linalg.norm(v, axis=1, keepdims=True)

    def lookup(self, message):
        """The closest question staff answered before, if it is close enough."""
        self.refresh()
        if not self.items:
            return None
        m = np.array(self.embed([message])[0], dtype=float)
        scores = self.vectors @ (m / np.linalg.norm(m))
        best = int(np.argmax(scores))
        found = dict(self.items[best], similarity=round(float(scores[best]), 2))
        return found if found["similarity"] >= MIN_SIMILARITY else None