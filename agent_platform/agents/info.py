# Info agent, first version (no AI yet): finds the policy section closest to
# the question and returns it. If nothing is close enough, it says it doesn't know.
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions

from agent_platform import client

POLICIES_DIR = client.CLIENT_DIR / "policies"
MIN_SIMILARITY = 0.40   # first guess: below this, the closest section is not close enough


def files_signature(folder):
    """When each policy file last changed: if this changes, the index is built again."""
    return tuple((f.name, f.stat().st_mtime_ns) for f in sorted(folder.glob("*.md")))


def read_sections(folder):
    """Cut every policy file into sections, one per '## ' heading."""
    sections = []
    for file in sorted(folder.glob("*.md")):
        for part in file.read_text(encoding="utf-8").split("## "):
            part = part.strip()
            if part:
                title, _, text = part.partition("\n")
                sections.append({"title": title.strip(), "text": text.strip(), "source": file.name})
    return sections


class InfoAgent:
    def __init__(self, policies_dir=POLICIES_DIR):
        self.policies_dir = policies_dir
        self.store = chromadb.Client()  # kept in memory, rebuilt each time the app starts
        self.collection, self.signature, self.builds = None, None, 0
        self.build()

    def build(self):
        """Index every policy section into a NEW collection, and switch to it only when it is ready.
        An empty or broken policy file keeps the last good index. Returns True if it switched."""
        signature = files_signature(self.policies_dir)
        try:
            sections = read_sections(self.policies_dir)
            if not sections:
                return False                             # empty or half-saved file: keep the last index
            self.builds += 1
            name = f"policies-{id(self)}-{self.builds}"
            collection = self.store.get_or_create_collection(
                name,
                embedding_function=embedding_functions.DefaultEmbeddingFunction(),
                metadata={"hnsw:space": "cosine"},
            )
            collection.add(
                ids=[f"section-{i}" for i in range(len(sections))],
                documents=[s["title"] + ". " + s["text"] for s in sections],   # what gets turned into numbers
                metadatas=sections,                                             # what we show back
            )
        except Exception:
            return False                                 # keep the last good index, try again next message
        old, self.collection, self.signature = self.collection, collection, signature
        if old is not None:
            self.store.delete_collection(old.name)       # the old index is no longer needed
        return True

    def refresh(self):
        """Build the index again if a policy file changed. Returns True if it did."""
        if files_signature(self.policies_dir) == self.signature:
            return False
        return self.build()

    def handle(self, message, state=None):
        if self.collection is None:                      # no policy text could be read at all
            return {"status": "no_answer", "answer": "", "data": {"problem": "no policies indexed"}}
        result = self.collection.query(query_texts=[message], n_results=1)
        section = result["metadatas"][0][0]
        similarity = 1 - result["distances"][0][0]      # Chroma gives a distance; 1 - distance = similarity
        data = {"closest section": section["title"], "similarity": round(similarity, 2)}
        if similarity < MIN_SIMILARITY:
            return {"status": "no_answer", "answer": "", "data": data}
        answer = f"{section['text']} (Source: our {section['title'].lower()} policy)"
        return {"status": "ok", "answer": answer, "data": data}