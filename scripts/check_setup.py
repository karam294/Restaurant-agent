# Checks that the libraries are installed and that the embedding model works.
# The first run downloads a small model (about 80 MB), so it needs internet once.
import numpy as np
import rdflib
import chromadb
import yaml
import rapidfuzz
import streamlit
from chromadb.utils import embedding_functions

print("rdflib", rdflib.__version__, "| chromadb", chromadb.__version__, "| streamlit", streamlit.__version__)

embed = embedding_functions.DefaultEmbeddingFunction()  # all-MiniLM-L6-v2, runs locally
sentences = [
    "Is the hummus sesame-free?",
    "Does the hummus have sesame in it?",
    "Table for 4 tomorrow at 8 pm",
]
try:
    v = np.array(embed(sentences), dtype=float)
except Exception as err:
    raise SystemExit("Libraries OK, but the embedding model could not be downloaded:\n"
                     + str(err) + "\nCheck your internet connection and run this script again.")
v = v / np.linalg.norm(v, axis=1, keepdims=True)
print("similar questions:  ", round(float(v[0] @ v[1]), 2))
print("different questions:", round(float(v[0] @ v[2]), 2))
print("Setup OK: the first number should be clearly higher than the second.")
