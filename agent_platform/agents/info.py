# Info agent, first version (no AI yet): finds the policy section closest to
# the question and returns it. If nothing is close enough, it says it doesn't know.
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions

POLICIES_DIR = Path(__file__).parent.parent.parent / "clients" / "olive_thyme" / "policies"
MIN_SIMILARITY = 0.40   # first guess: below this, the closest section is not close enough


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
        client = chromadb.Client()      # kept in memory, rebuilt each time the app starts
        self.collection = client.get_or_create_collection(
            "policies",
            embedding_function=embedding_functions.DefaultEmbeddingFunction(),
            metadata={"hnsw:space": "cosine"},
        )
        sections = read_sections(policies_dir)
        self.collection.add(
            ids=[f"section-{i}" for i in range(len(sections))],
            documents=[s["title"] + ". " + s["text"] for s in sections],   # what gets turned into numbers
            metadatas=sections,                                             # what we show back
        )

    def handle(self, message,state=None):
        result = self.collection.query(query_texts=[message], n_results=1)
        section = result["metadatas"][0][0]
        similarity = 1 - result["distances"][0][0]      # Chroma gives a distance; 1 - distance = similarity
        data = {"closest section": section["title"], "similarity": round(similarity, 2)}
        if similarity < MIN_SIMILARITY:
            return {"status": "no_answer", "answer": "", "data": data}
        answer = f"{section['text']} (Source: our {section['title'].lower()} policy)"
        return {"status": "ok", "answer": answer, "data": data}