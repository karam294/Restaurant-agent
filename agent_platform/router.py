# The router: decides which agent should answer, and how sure it is.
from pathlib import Path

import numpy as np
import yaml
from chromadb.utils import embedding_functions

CLIENT_DIR = Path(__file__).parent.parent / "clients" / "olive_thyme"


class Router:
    def __init__(self, client_dir=CLIENT_DIR):
        config = yaml.safe_load((client_dir / "config.yaml").read_text(encoding="utf-8"))
        self.thresholds = config["thresholds"]
        examples = yaml.safe_load((client_dir / "examples.yaml").read_text(encoding="utf-8"))
        self.embed = embedding_functions.DefaultEmbeddingFunction()
        # Turn every example sentence into numbers once, when the router starts.
        self.example_vectors = {
            intent: self._vectors(sentences) for intent, sentences in examples.items()
        }

    def _vectors(self, sentences):
        v = np.array(self.embed(sentences), dtype=float)
        return v / np.linalg.norm(v, axis=1, keepdims=True)  # length 1: a dot product is then the similarity

    def scores(self, message):
        m = self._vectors([message])[0]
        # For each intent: how close is the message to that intent's closest example?
        return {intent: float(np.max(vectors @ m)) for intent, vectors in self.example_vectors.items()}

    def decide(self, message):
        scores = self.scores(message)
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        best, best_score = ranked[0]
        second, second_score = ranked[1]
        gap = best_score - second_score
        t = self.thresholds
        if best_score >= t["route"] and gap >= t["min_gap"]:
            action = "route"       # sure: send it to that agent
        elif best_score >= t["ask"]:
            action = "ask"         # unsure: ask a short question
        else:
            action = "dont_know"   # nothing matches: "I don't know" and offer staff
        return {"action": action, "intent": best, "second": second,
                "score": round(best_score, 2), "gap": round(gap, 2), "all": scores}


# This part only runs when you start this file directly, to try it out.
if __name__ == "__main__":
    router = Router()
    messages = [
        "Is the falafel sesame free?",
        "table for 2 on friday please",
        "until when are you open?",
        "can I talk to the manager",
        "is it available tonight?",
        "what's the weather in Paris?",
    ]
    for message in messages:
        d = router.decide(message)
        print(f"{message:30} -> {d['action']:9} {d['intent']:8} score {d['score']:.2f}  gap {d['gap']:.2f}")